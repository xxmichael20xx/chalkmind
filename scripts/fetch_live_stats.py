"""Fetch live public view/like/comment counts for posted Chalk Mind videos.

Reads YouTube and TikTok URLs from data/video_tracker.json using yt-dlp (no API keys),
saves a timestamped snapshot to data/live_stats.json, and flags TikTok 0-view locks.
Instagram and Facebook block logged-out automated reads and remain manual.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
TRACKER_FILE = ROOT_DIR / "data" / "video_tracker.json"
OUT_FILE = ROOT_DIR / "data" / "live_stats.json"


def _to_int(val: str) -> int | None:
    s = val.strip()
    return int(s) if s.isdigit() else None


def fetch_url_stats(url: str) -> dict[str, Any]:
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--skip-download",
        "--no-warnings",
        "--print",
        "%(view_count)s\t%(like_count)s\t%(comment_count)s\t%(repost_count)s",
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"url": url, "ok": False, "error": (proc.stderr or "empty output").strip()[:160]}

    parts = proc.stdout.strip().splitlines()[-1].split("\t")
    while len(parts) < 4:
        parts.append("NA")
    return {
        "url": url,
        "ok": True,
        "views": _to_int(parts[0]),
        "likes": _to_int(parts[1]),
        "comments": _to_int(parts[2]),
        "shares": _to_int(parts[3]),
    }


def collect() -> dict[str, Any]:
    if not TRACKER_FILE.exists():
        raise FileNotFoundError(f"Missing {TRACKER_FILE}")
    tracker = json.loads(TRACKER_FILE.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    yt_total = 0
    tt_total = 0
    tt_checked = 0
    tt_zero = 0

    for video in tracker.get("videos", []):
        posts = video.get("posts", {})
        row: dict[str, Any] = {
            "slug": video["slug"],
            "title": video.get("title", video["slug"]),
            "stage": video.get("stage", ""),
            "posted_at": (video.get("timeline") or {}).get("posted_at"),
            "youtube": None,
            "tiktok": None,
        }
        yt_url = (posts.get("youtube") or {}).get("url")
        if yt_url:
            stats = fetch_url_stats(yt_url)
            row["youtube"] = stats
            if stats.get("ok") and stats.get("views") is not None:
                yt_total += stats["views"]

        tt_url = (posts.get("tiktok") or {}).get("url")
        if tt_url:
            stats = fetch_url_stats(tt_url)
            row["tiktok"] = stats
            if stats.get("ok") and stats.get("views") is not None:
                tt_checked += 1
                tt_total += stats["views"]
                if stats["views"] == 0:
                    tt_zero += 1

        rows.append(row)

    result = {
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "totals": {
            "youtube_views": yt_total,
            "tiktok_views": tt_total,
        },
        "alerts": {
            "tiktok_zero_view_alert": tt_checked >= 2 and tt_zero == tt_checked,
            "tiktok_zero_count": tt_zero,
            "tiktok_checked": tt_checked,
        },
        "videos": rows,
        "manual_only_platforms": ["instagram", "facebook"],
    }
    OUT_FILE.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    res = collect()
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
