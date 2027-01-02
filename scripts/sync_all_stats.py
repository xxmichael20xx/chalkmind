"""One-command 4-platform stats sync + visual PDF snapshot for Chalk Mind.

Workflow:
  1. Auto-discovers the newest Meta Business Suite CSV in ~/Downloads/
     (supports both Facebook Reels and Instagram Reels rows in one export).
  2. Merges live public YouTube + TikTok stats via scripts/fetch_live_stats.py
     (with high-water guard so cached public counts never regress Studio numbers).
  3. Upserts exact metrics into data/analytics.json (zero duplicates) and computes deltas.
  4. Renders ChalkMind_Stats_Snapshot.pdf (inline vector SVG charts + scoreboard)
     via headless Microsoft Edge (--user-data-dir isolated, $0 local spend).

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\sync_all_stats.py
  .\\.venv\\Scripts\\python.exe scripts\\sync_all_stats.py --skip-live
  .\\.venv\\Scripts\\python.exe scripts\\sync_all_stats.py --csv "C:\\path\\to\\export.csv"
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
import shutil
import statistics
import subprocess
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import fetch_live_stats

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
TRACKER_FILE = DATA_DIR / "video_tracker.json"
ANALYTICS_FILE = DATA_DIR / "analytics.json"
LIVE_STATS_FILE = DATA_DIR / "live_stats.json"
DEFAULT_PDF = ROOT_DIR / "ChalkMind_Stats_Snapshot.pdf"
EDGE_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

# Deterministic keyword anchors for Meta CSV titles/captions -> video slug
SLUG_HINTS: dict[str, list[str]] = {
    "five-second-memory-trick": ["brain forget", "forgetting curve", "5-second fix", "90% of what you read"],
    "why-wind-turbines-have-three-blades": ["wind turbines never have two or four", "always three", "gyroscopic balance"],
    "what-happens-if-you-eat-moldy-food": ["moldy bread", "moldy food", "toss it vs trim it"],
    "what-if-you-just-keep-digging": ["digging straight through the earth", "stopped at 12 km"],
    "why-the-moons-orbit-is-weird": ["moon looping backward", "moon's orbit"],
    "magnetic-shadow-effect": ["shadow blister effect", "shadows bulge and snap"],
    "cooling-tower-hourglass": ["cooling towers hourglass", "not toxic smoke"],
    "train-buffer-stops": ["steel bumper at the end of a train track", "modern friction stops"],
    "la-aqueduct-gravity-siphon": ["los angeles moves mountain water", "jawbone canyon", "233 miles"],
    "euv-microchip-laser-mirrors": ["shooting molten metal 50,000", "13.5 nm light", "atomic mirrors"],
    "titanic-watertight-bulkheads": ["titanic's 16 watertight rooms", "tipped ice-cube tray"],
    "wind-turbine-blade-mountain-transport": ["250-foot wind turbine blades", "tilt giant wind turbine blades", "18 tons of steel ballast"],
    "statue-of-liberty-penny-thin-skin": ["statue of liberty hollow", "two pennies thick", "gustave eiffel"],
    "chimp-working-memory-tradeoff": ["5-year-old chimp", "0.21 seconds", "ayumu", "snapshot memory"],
    "why-helicopters-need-tail-rotors": ["helicopter tail rotor", "tiny tail propeller", "bladeless notar", "twin-rotor chinook"],
    "guitar-strings-sharp-kink-myth": ["guitar string", "sharp corners", "smooth curves", "soundhole", "jump rope"],
    "why-wind-turbines-look-slow-stop-storms": ["painfully slow", "180 mph", "feather", "55 mph", "storm-control", "stop during storms"],
    "why-dirt-roads-get-washboards": ["washboard", "dirt roads", "launch ramps", "moist clay", "skim the tops"],
    "how-skyscraper-cranes-build-themselves": ["skyscraper crane", "appear overnight", "climbing cage", "60 stories", "builder construction"],
    "whirlpool-rotating-water-myths": ["whirlpool", "rotating water", "sink drains", "saltstraumen", "anti-vortex", "coriolis"],
    "science-facts-behind-unit-systems": ["unit systems", "mars climate orbiter", "125-million", "le grand k", "cesium", "planck"],
    "hair-clippers-dont-spin": ["hair clipper", "clippers don't spin", "slice your skin", "zero-gapped", "taper lever", "two stacked steel combs"],
}


def _to_int(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s in {"--", "N/A", "NA"}:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s in {"--", "N/A", "NA"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def find_newest_meta_csv(downloads_dir: Path) -> Path | None:
    if not downloads_dir.exists():
        return None
    candidates = sorted(
        downloads_dir.glob("*Content*Summary*.csv"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def _extract_id(url: str) -> str | None:
    m = re.search(r"/(?:reel|video|media|p)/([A-Za-z0-9_-]+)", url or "")
    return m.group(1) if m else None


def match_csv_row_to_slug(
    row: dict[str, str],
    videos: list[dict[str, Any]],
    platform: str,
) -> str | None:
    permalink = (row.get("Permalink") or "").strip()
    perm_id = _extract_id(permalink)
    if perm_id:
        for v in videos:
            tracked_url = ((v.get("posts") or {}).get(platform) or {}).get("url") or ""
            if perm_id and perm_id in tracked_url:
                return v["slug"]

    blob = " ".join(
        str(row.get(k) or "") for k in ("Title", "Description", "Caption")
    ).lower()
    if not blob.strip():
        return None

    for slug, phrases in SLUG_HINTS.items():
        if any(p in blob for p in phrases):
            return slug

    # Fallback: token overlap against tracker titles
    blob_tokens = set(re.findall(r"[a-z0-9]{4,}", blob))
    best_slug: str | None = None
    best_score = 0
    for v in videos:
        title_tokens = set(re.findall(r"[a-z0-9]{4,}", (v.get("title") or "").lower()))
        overlap = len(blob_tokens & title_tokens)
        if overlap >= 3 and overlap > best_score:
            best_score = overlap
            best_slug = v["slug"]
    return best_slug


def parse_meta_csv(
    csv_path: Path,
    videos: list[dict[str, Any]],
    ts: str,
    allowed_fb_page_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    parsed: list[dict[str, Any]] = []
    unmatched: list[str] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            post_type = (row.get("Post type") or "").strip().lower()
            if post_type in {"photo", "photos", "status", "link"}:
                continue

            permalink = (row.get("Permalink") or "").strip().lower()
            if "instagram.com" in permalink or "ig reel" in post_type:
                platform = "instagram"
            elif "facebook.com" in permalink or post_type in {"reel", "video", "reels", "videos"}:
                platform = "facebook"
                row_page_id = (row.get("Page ID") or "").strip()
                if allowed_fb_page_id and row_page_id and row_page_id != allowed_fb_page_id:
                    continue
            else:
                continue

            slug = match_csv_row_to_slug(row, videos, platform)
            if not slug:
                title_snip = (row.get("Title") or row.get("Description") or permalink)[:70].replace("\n", " ")
                unmatched.append(f"[{platform}] {title_snip}")
                continue

            views = _to_int(row.get("Views") or row.get("Plays") or row.get("Reach"))
            viewers = _to_int(row.get("Viewers") or row.get("Reach"))
            impressions = _to_int(row.get("Impressions"))
            interactions = _to_int(row.get("Interactions"))
            reactions = _to_int(row.get("Reactions") or row.get("Likes"))
            comments = _to_int(row.get("Comments"))
            shares = _to_int(row.get("Shares"))
            saves = _to_int(row.get("Saves"))
            follows = _to_int(row.get("Net follows") or row.get("Follows"))
            avg_sec = _to_float(row.get("Average Seconds viewed"))
            dur_sec = _to_float(row.get("Duration (sec)"))
            dist = (row.get("Distribution") or "").strip()

            entry: dict[str, Any] = {
                "slug": slug,
                "platform": platform,
                "logged_at": ts,
            }
            if views is not None:
                entry["views"] = views
            if viewers is not None:
                entry["viewers"] = viewers
            if impressions is not None:
                entry["impressions"] = impressions
            if interactions is not None:
                entry["engagement"] = interactions
            if reactions is not None:
                entry["reactions"] = reactions
            if comments is not None:
                entry["comments"] = comments
            if shares is not None:
                entry["shares"] = shares
            if saves is not None:
                entry["saves"] = saves
            if follows is not None:
                entry["follows"] = follows
            if avg_sec is not None:
                entry["avg_watch_sec"] = round(avg_sec, 2)
            if dur_sec is not None:
                entry["duration_sec"] = round(dur_sec, 2)
            if dist and dist != "--":
                entry["distribution"] = dist

            parts = [f"CSV sync ({csv_path.name[:24]}): {views if views is not None else 0:,} views"]
            if avg_sec is not None:
                parts.append(f"{avg_sec:.2f}s avg")
            if reactions:
                parts.append(f"{reactions} reactions")
            if comments:
                parts.append(f"{comments} comments")
            if shares:
                parts.append(f"{shares} shares")
            if saves:
                parts.append(f"{saves} saves")
            if dist and dist != "--":
                parts.append(f"{dist} dist")
            entry["note"] = ", ".join(parts) + "."
            parsed.append(entry)

    return parsed, unmatched


def recompute_vs_normal(entries: list[dict[str, Any]]) -> None:
    for platform in ("youtube", "facebook", "tiktok", "instagram"):
        vals = sorted(
            e["views"]
            for e in entries
            if e.get("platform") == platform and isinstance(e.get("views"), int) and e["views"] > 0
        )
        if not vals:
            continue
        med = statistics.median(vals)
        if med <= 0:
            continue
        for e in entries:
            if e.get("platform") == platform and isinstance(e.get("views"), int):
                e["vs_normal"] = round(e["views"] / med, 2)


def render_pdf_snapshot(
    tracker: dict[str, Any],
    analytics: dict[str, Any],
    deltas: list[dict[str, Any]],
    csv_name: str | None,
    ts_label: str,
    out_pdf: Path,
) -> int:
    edge_exe = next((p for p in EDGE_CANDIDATES if p.exists()), None)
    if not edge_exe:
        raise FileNotFoundError("Microsoft Edge not found for headless PDF rendering.")

    entries = analytics.get("entries", [])
    by_key = {(e["slug"], e["platform"]): e for e in entries}
    posted = [v for v in tracker.get("videos", []) if v.get("stage") == "posted"]
    approved = [v for v in tracker.get("videos", []) if v.get("stage") == "approved"]

    platform_order = ["youtube", "facebook", "tiktok", "instagram"]
    platform_labels = {"youtube": "YouTube", "facebook": "Facebook", "tiktok": "TikTok", "instagram": "Instagram"}
    platform_colors = {"youtube": "#ef4444", "facebook": "#2563eb", "tiktok": "#0f172a", "instagram": "#d946ef"}
    totals = {
        pl: sum((e.get("views") or 0) for e in entries if e.get("platform") == pl)
        for pl in platform_order
    }
    grand = sum(totals.values())
    max_log = math.log10(max(totals.values()) + 1) if grand > 0 else 1.0

    # SVG 1: 4-Platform Reach Bars
    svg_bars = []
    for i, pl in enumerate(platform_order):
        y = 20 + i * 32
        v = totals[pl]
        w = max(8, int((math.log10(v + 1) / max_log) * 205)) if v > 0 else 4
        share = (v / grand * 100) if grand > 0 else 0
        svg_bars.append(
            f'<text x="76" y="{y+13}" text-anchor="end" font-size="10" font-weight="700" fill="#0f172a">{platform_labels[pl]}</text>'
            f'<rect x="82" y="{y}" width="{w}" height="18" rx="4" fill="{platform_colors[pl]}"/>'
            f'<text x="{82+w+6}" y="{y+13}" font-size="9.5" font-weight="700" fill="#0f172a">{v:,} ({share:.1f}%)</text>'
        )

    # SVG 2: FB Avg Watch Time (top 7 with avg_watch_sec)
    fb_watch = []
    for v in posted:
        e = by_key.get((v["slug"], "facebook"))
        if e and e.get("avg_watch_sec") is not None:
            fb_watch.append((v["slug"], float(e["avg_watch_sec"]), e.get("views") or 0))
    fb_watch.sort(key=lambda x: x[1], reverse=True)
    fb_watch = fb_watch[:7]
    svg_watch = []
    max_w = max([x[1] for x in fb_watch] + [20.0]) * 1.12
    gate_x = 112 + int((20.0 / max_w) * 175)
    gate_unlocked = bool(fb_watch and fb_watch[0][1] >= 20.0)
    gate_label = "20s gate UNLOCKED" if gate_unlocked else "20s TikTok 61s gate"
    svg_watch.append(f'<line x1="{gate_x}" y1="8" x2="{gate_x}" y2="146" stroke="#16a34a" stroke-width="1.2" stroke-dasharray="3,2" opacity="0.65"/>')
    svg_watch.append(f'<text x="{min(352, gate_x + 4) if gate_unlocked else gate_x - 2}" y="156" text-anchor="{"start" if gate_unlocked else "end"}" font-size="8" font-weight="700" fill="#15803d">{gate_label}</text>')
    for i, (slug, sec, views) in enumerate(fb_watch):
        y = 14 + i * 19
        w = max(6, int((sec / max_w) * 175))
        col = "#16a34a" if sec >= 15 else ("#f59e0b" if sec >= 7 else "#dc2626")
        short_slug = slug.replace("why-", "").replace("what-", "")[:19]
        svg_watch.append(
            f'<text x="106" y="{y+10}" text-anchor="end" font-size="8.5" fill="#1e293b">{html.escape(short_slug)}</text>'
            f'<rect x="112" y="{y}" width="{w}" height="12" rx="3" fill="{col}"/>'
            f'<text x="{112+w+5}" y="{y+10}" font-size="8.5" font-weight="700" fill="#0f172a" stroke="#ffffff" stroke-width="3" paint-order="stroke">{sec:.1f}s</text>'
        )

    # Per-video scoreboard rows
    video_rows = []
    for idx, v in enumerate(posted, 1):
        slug = v["slug"]
        cells = []
        row_total = 0
        for pl in platform_order:
            e = by_key.get((slug, pl))
            val = e.get("views") if e else None
            if isinstance(val, int):
                row_total += val
                vs = e.get("vs_normal")
                cls = "text-green" if (vs is not None and vs >= 2.0) else ("text-red" if (vs is not None and vs < 0.5 and val > 0) else "")
                cells.append(f'<td class="num {cls}">{val:,}</td>')
            else:
                cells.append('<td class="num muted">—</td>')
        fb_e = by_key.get((slug, "facebook")) or {}
        avg_s = f"{fb_e['avg_watch_sec']:.1f}s" if fb_e.get("avg_watch_sec") is not None else "—"
        saves_shares = f"{fb_e.get('saves') or 0}s / {fb_e.get('shares') or 0}sh" if (fb_e.get("saves") or fb_e.get("shares")) else "—"
        video_rows.append(
            f"<tr><td>{idx}</td><td><strong>{html.escape(slug)}</strong></td>"
            f"{''.join(cells)}"
            f'<td class="num">{avg_s}</td><td class="num">{saves_shares}</td>'
            f'<td class="num"><strong>{row_total:,}</strong></td></tr>'
        )

    # Top Movers rows
    movers = sorted([d for d in deltas if d["delta"] > 0], key=lambda x: x["delta"], reverse=True)[:8]
    if movers:
        mover_html = "".join(
            f"<tr><td>{html.escape(m['slug'])}</td><td>{platform_labels[m['platform']]}</td>"
            f"<td class='num'>{m['old']:,} → {m['new']:,}</td>"
            f"<td class='num text-green'>+{m['delta']:,}</td></tr>"
            for m in movers
        )
    else:
        mover_html = "<tr><td colspan='4' class='muted'>No new view deltas since previous snapshot (all stats up to date).</td></tr>"

    snap_fb = (analytics.get("account_snapshots") or {}).get("facebook") or {}
    snap_tt = (analytics.get("account_snapshots") or {}).get("tiktok") or {}
    fb_followers = snap_fb.get("total_followers", 43)
    tt_daily = snap_tt.get("daily_active") or []
    tt_card_html = ""
    if tt_daily:
        max_dv = max(d.get("views", 0) for d in tt_daily) or 1
        bar_w = max(14, min(32, int(290 / len(tt_daily)) - 4))
        tt_svg = []
        for idx_d, d in enumerate(tt_daily):
            bx = 26 + idx_d * (bar_w + 6)
            bh = max(3, int((d["views"] / max_dv) * 86))
            by = 104 - bh
            lbl = d["date"].replace("December ", "D").replace("January ", "J")
            fill = "#16a34a" if d["views"] == max_dv else "#0f172a"
            tt_svg.append(
                f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="3" fill="{fill}"/>'
                f'<text x="{bx + bar_w/2:.1f}" y="{by - 3}" text-anchor="middle" font-size="7.5" font-weight="700" fill="#0f172a">{d["views"]}</text>'
                f'<text x="{bx + bar_w/2:.1f}" y="116" text-anchor="middle" font-size="7.5" fill="#64748b">{html.escape(lbl)}</text>'
            )
        peak = snap_tt.get("peak_day") or {}
        tt_card_html = f"""
  <div class="card" style="margin-top:10px;">
    <div class="title">5. TikTok Studio Daily Views ({html.escape(snap_tt.get('window', ''))}) <span>Total: {snap_tt.get('views', 0):,} views · {snap_tt.get('likes', 0)} likes · Peak: {peak.get('views', 0):,} ({html.escape(str(peak.get('date', '')))})</span></div>
    <svg viewBox="0 0 {max(340, 44 + len(tt_daily) * (bar_w + 6))} 124" width="100%" height="122" xmlns="http://www.w3.org/2000/svg">
      {''.join(tt_svg)}
    </svg>
  </div>"""

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>Chalk Mind — Live Stats Snapshot</title>
<style>
  @page {{ size: A4 portrait; margin: 12mm; }}
  * {{ box-sizing: border-box; print-color-adjust: exact; -webkit-print-color-adjust: exact; }}
  body {{ margin: 0; font-family: "Segoe UI", Arial, sans-serif; color: #0f172a; font-size: 10px; line-height: 1.4; }}
  .banner {{ background: linear-gradient(135deg, #0f172a, #1e293b); color: #f8fafc; border-radius: 10px; padding: 14px 18px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 11px; border-bottom: 4px solid #eab308; }}
  .banner h1 {{ margin: 0; font-size: 18px; font-weight: 800; }}
  .banner .sub {{ margin-top: 2px; font-size: 10px; color: #cbd5e1; }}
  .pill {{ display: inline-block; white-space: nowrap; padding: 2px 8px; border-radius: 999px; font-size: 9px; font-weight: 800; background: #eab308; color: #0f172a; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 11px; }}
  .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 9px 11px; }}
  .kpi-label {{ font-size: 8.5px; text-transform: uppercase; color: #64748b; font-weight: 700; }}
  .kpi-val {{ font-size: 18px; font-weight: 800; margin: 2px 0; }}
  .kpi-sub {{ font-size: 8.8px; color: #475569; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 11px; }}
  .card {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; background: #fff; break-inside: avoid; }}
  .title {{ font-size: 11.5px; font-weight: 800; border-bottom: 1.5px solid #e2e8f0; padding-bottom: 4px; margin: 0 0 7px; display: flex; justify-content: space-between; }}
  .title span {{ font-size: 8.8px; font-weight: 600; color: #64748b; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 8.8px; }}
  th {{ background: #f1f5f9; padding: 4.5px 6px; text-align: left; border-bottom: 1.5px solid #cbd5e1; font-weight: 700; }}
  td {{ padding: 4px 6px; border-bottom: 1px solid #e2e8f0; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .num {{ text-align: right; font-family: Consolas, monospace; font-variant-numeric: tabular-nums; }}
  .text-green {{ color: #15803d; font-weight: 700; }}
  .text-red {{ color: #b91c1c; font-weight: 700; }}
  .muted {{ color: #64748b; }}
  .footer {{ margin-top: 8px; padding-top: 5px; border-top: 1px solid #e2e8f0; display: flex; justify-content: space-between; font-size: 8.2px; color: #64748b; }}
</style>
</head>
<body>
  <div class="banner">
    <div>
      <h1>Chalk Mind — Live 4-Platform Stats Snapshot</h1>
      <div class="sub">Auto-synced via sync_all_stats.py · CSV: {html.escape(csv_name or 'none')} + Live yt-dlp</div>
    </div>
    <div style="text-align:right;font-size:9.5px;">
      <div><span class="pill">{len(posted)} POSTED · {len(approved)} APPROVED READY</span></div>
      <div style="margin-top:4px;color:#e2e8f0;">Synced: {html.escape(ts_label)}</div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-label">Grand Total Views</div>
      <div class="kpi-val">{grand:,}</div>
      <div class="kpi-sub">YT {totals['youtube']:,} · FB {totals['facebook']:,} · TT {totals['tiktok']:,} · IG {totals['instagram']:,}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">30-Day Progress</div>
      <div class="kpi-val">{len(posted)} / 30</div>
      <div class="kpi-sub">{len(posted)/30*100:.1f}% goal · {len(approved)} ready to ship</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">FB Followers &amp; Pull</div>
      <div class="kpi-val">{fb_followers}+</div>
      <div class="kpi-sub"><span class="text-green">30.6%</span> visit→follow · 0.34% visit rate</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Top Avg Watch (FB)</div>
      <div class="kpi-val">{fb_watch[0][1]:.1f}s</div>
      <div class="kpi-sub">{html.escape(fb_watch[0][0])} (<span class="{"text-green" if gate_unlocked else ""}">{"20s 61s gate UNLOCKED" if gate_unlocked else "20s unlocks 61s TT"}</span>)</div>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="title">1. Platform Reach Comparison <span>YT → FB → TT → IG</span></div>
      <svg viewBox="0 0 360 160" width="100%" height="156" xmlns="http://www.w3.org/2000/svg">
        {''.join(svg_bars)}
        <text x="10" y="154" font-size="8.2" fill="#64748b">Log-scaled bars for readability · Live YT/TT + Exact Meta CSV</text>
      </svg>
    </div>
    <div class="card">
      <div class="title">2. Facebook Avg Watch Time <span>Top 7 Reels</span></div>
      <svg viewBox="0 0 360 160" width="100%" height="156" xmlns="http://www.w3.org/2000/svg">
        {''.join(svg_watch)}
      </svg>
    </div>
  </div>

  <div class="card" style="margin-bottom:10px;">
    <div class="title">3. Full 4-Platform Scoreboard ({len(posted)} Posted Shorts) <span>YouTube → Facebook → TikTok → Instagram</span></div>
    <table>
      <thead>
        <tr>
          <th style="width:20px;">#</th>
          <th>Slug</th>
          <th class="num">YouTube</th>
          <th class="num">Facebook</th>
          <th class="num">TikTok</th>
          <th class="num">Instagram</th>
          <th class="num">FB Avg</th>
          <th class="num">Saves/Sh</th>
          <th class="num">Total</th>
        </tr>
      </thead>
      <tbody>{''.join(video_rows)}</tbody>
    </table>
  </div>

  <div class="card">
    <div class="title">4. Latest View Deltas (This Sync) <span>Top Movers</span></div>
    <table>
      <thead>
        <tr><th>Slug</th><th>Platform</th><th class="num">Change</th><th class="num">Delta</th></tr>
      </thead>
      <tbody>{mover_html}</tbody>
    </table>
  </div>{tt_card_html}

  <div class="footer">
    <span>Chalk Mind — Automated Stats Snapshot (sync_all_stats.py)</span>
    <span>Generated via Headless Edge ($0 Spend) · {html.escape(ts_label)}</span>
  </div>
</body>
</html>
"""

    tmp_dir = Path(tempfile.gettempdir()) / f"chalkmind_pdf_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_html = tmp_dir / "snapshot.html"
    tmp_profile = tmp_dir / "edge_profile"
    try:
        tmp_html.write_text(html_doc, encoding="utf-8")
        uri = tmp_html.resolve().as_uri()
        cmd = [
            str(edge_exe),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            f"--user-data-dir={tmp_profile}",
            f"--print-to-pdf={out_pdf.resolve()}",
            uri,
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        if not out_pdf.exists():
            raise RuntimeError(f"Edge exited 0 but PDF missing: {out_pdf}")
        return out_pdf.stat().st_size
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-sync Meta CSV + live YT/TT stats and export visual PDF.")
    parser.add_argument("--csv", action="append", default=[], help="Explicit path(s) to Meta Business Suite CSV export(s)")
    parser.add_argument("--downloads", default=str(Path.home() / "Downloads"), help="Folder to scan for newest Meta CSV")
    parser.add_argument("--skip-live", action="store_true", help="Reuse cached data/live_stats.json instead of querying yt-dlp")
    parser.add_argument("--no-pdf", action="store_true", help="Skip PDF export")
    parser.add_argument("--pdf-out", default=str(DEFAULT_PDF), help="Output PDF path")
    args = parser.parse_args()

    now_dt = datetime.now().astimezone()
    ts = now_dt.isoformat(timespec="seconds")
    ts_label = now_dt.strftime("%b %d, %Y · %H:%M UTC%z")

    tracker = json.loads(TRACKER_FILE.read_text(encoding="utf-8"))
    analytics = json.loads(ANALYTICS_FILE.read_text(encoding="utf-8"))
    brand_cfg_path = DATA_DIR / "brand_channels.json"
    allowed_fb_page_id: str | None = None
    if brand_cfg_path.exists():
        try:
            allowed_fb_page_id = str(
                ((json.loads(brand_cfg_path.read_text(encoding="utf-8")).get("channels") or {}).get("facebook") or {}).get("profile_id")
                or ""
            ).strip() or None
        except Exception:  # noqa: BLE001
            allowed_fb_page_id = None
    videos = tracker.get("videos", [])
    entries = analytics.setdefault("entries", [])
    index = {(e["slug"], e["platform"]): i for i, e in enumerate(entries)}
    deltas: list[dict[str, Any]] = []

    def upsert(item: dict[str, Any], high_water: bool = False) -> None:
        key = (item["slug"], item["platform"])
        if key in index:
            cur = entries[index[key]]
            old_v = cur.get("views")
            new_v = item.get("views")
            if high_water and isinstance(old_v, int) and isinstance(new_v, int) and new_v < old_v:
                item = dict(item)
                item["views"] = old_v
                new_v = old_v
            if isinstance(old_v, int) and isinstance(new_v, int) and new_v != old_v:
                deltas.append({"slug": key[0], "platform": key[1], "old": old_v, "new": new_v, "delta": new_v - old_v})
            elif old_v is None and isinstance(new_v, int) and new_v > 0:
                deltas.append({"slug": key[0], "platform": key[1], "old": 0, "new": new_v, "delta": new_v})
            cur.update(item)
        else:
            entries.append(item)
            index[key] = len(entries) - 1
            if isinstance(item.get("views"), int) and item["views"] > 0:
                deltas.append({"slug": key[0], "platform": key[1], "old": 0, "new": item["views"], "delta": item["views"]})

    # 1. Meta Business Suite CSV(s) (FB + IG)
    csv_paths: list[Path] = [Path(c) for c in args.csv if c]
    if not csv_paths:
        newest = find_newest_meta_csv(Path(args.downloads))
        if newest:
            csv_paths = [newest]
    matched_csv = 0
    unmatched_csv: list[str] = []
    used_csv_names: list[str] = []
    for csv_path in csv_paths:
        if csv_path.exists():
            used_csv_names.append(csv_path.name)
            csv_items, unmatched = parse_meta_csv(csv_path, videos, ts, allowed_fb_page_id=allowed_fb_page_id)
            unmatched_csv.extend(unmatched)
            for item in csv_items:
                upsert(item, high_water=False)
                matched_csv += 1

    # 2. Live YouTube + TikTok (yt-dlp)
    if args.skip_live and LIVE_STATS_FILE.exists():
        live = json.loads(LIVE_STATS_FILE.read_text(encoding="utf-8"))
    else:
        live = fetch_live_stats.collect()

    live_updated = 0
    for row in live.get("videos", []):
        slug = row["slug"]
        for pl in ("youtube", "tiktok"):
            st = row.get(pl)
            if not st or not st.get("ok"):
                continue
            item: dict[str, Any] = {"slug": slug, "platform": pl, "logged_at": ts}
            if st.get("views") is not None:
                item["views"] = st["views"]
            if st.get("likes") is not None:
                item["likes"] = st["likes"]
            if st.get("comments") is not None:
                item["comments"] = st["comments"]
            if st.get("shares") is not None:
                item["shares"] = st["shares"]
            upsert(item, high_water=True)
            live_updated += 1

    # 3. Verify zero duplicates & recompute vs_normal
    keys = [(e["slug"], e["platform"]) for e in entries]
    assert len(keys) == len(set(keys)), "Duplicate (slug, platform) entries found!"
    recompute_vs_normal(entries)
    ANALYTICS_FILE.write_text(json.dumps(analytics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 4. Render visual PDF snapshot
    csv_label = " + ".join(used_csv_names) if used_csv_names else None
    pdf_path = Path(args.pdf_out)
    pdf_bytes = 0
    if not args.no_pdf:
        pdf_bytes = render_pdf_snapshot(tracker, analytics, deltas, csv_label, ts_label, pdf_path)

    totals = {
        pl: sum((e.get("views") or 0) for e in entries if e.get("platform") == pl)
        for pl in ("youtube", "facebook", "tiktok", "instagram")
    }
    summary = {
        "synced_at": ts,
        "csv_used": used_csv_names if used_csv_names else None,
        "matched_csv_rows": matched_csv,
        "unmatched_csv_rows": unmatched_csv,
        "live_rows_synced": live_updated,
        "totals": totals,
        "grand_total_views": sum(totals.values()),
        "deltas": deltas,
        "pdf_path": str(pdf_path) if not args.no_pdf else None,
        "pdf_bytes": pdf_bytes,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
