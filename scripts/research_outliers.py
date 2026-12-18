"""Outlier Research Agent (Steps 1-3 of the Content Agent pipeline).

Fetches the latest N videos from configured accounts via yt-dlp, computes each
account's median view count, and flags outliers exceeding the configured
multiplier (default 5x, configurable to 10x).
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ACCOUNTS_FILE = DATA_DIR / "niche_accounts.json"
OUTLIERS_FILE = DATA_DIR / "outliers.json"


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fetch_account_videos(url: str, limit: int = 30) -> list[dict[str, Any]]:
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--dump-single-json",
        "--playlist-end",
        str(limit),
        "--no-warnings",
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp failed for {url}: {proc.stderr.strip()[:300]}")

    data = json.loads(proc.stdout)
    entries = data.get("entries") or []
    videos: list[dict[str, Any]] = []
    for entry in entries:
        if not entry:
            continue
        views = entry.get("view_count")
        if views is None:
            continue
        video_url = entry.get("webpage_url") or entry.get("url") or ""
        if video_url and not video_url.startswith("http"):
            video_url = f"https://www.youtube.com/watch?v={video_url}"
        videos.append(
            {
                "id": entry.get("id", ""),
                "title": (entry.get("title") or "").strip(),
                "views": int(views),
                "url": video_url,
                "duration": entry.get("duration"),
            }
        )

    # Fallback for YouTube /shorts tabs where --flat-playlist omits view_count
    if not videos and entries:
        cap = min(limit, 15)
        fb_cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--skip-download",
            "--no-warnings",
            "--ignore-errors",
            "--playlist-end",
            str(cap),
            "--print",
            "%(id)s\t%(view_count)s\t%(duration)s\t%(webpage_url)s\t%(title)s",
            url,
        ]
        fb_proc = subprocess.run(fb_cmd, capture_output=True, text=True, check=False)
        for line in fb_proc.stdout.splitlines():
            parts = line.split("\t", 4)
            if len(parts) < 5 or not parts[1].isdigit():
                continue
            vid, vcount, dur, vurl, title = parts
            videos.append(
                {
                    "id": vid,
                    "title": title.strip(),
                    "views": int(vcount),
                    "url": vurl.strip(),
                    "duration": int(float(dur)) if dur.replace(".", "", 1).isdigit() else None,
                }
            )
    return videos


def scan_outliers(
    urls: list[str] | None = None,
    limit: int | None = None,
    multiplier: float | None = None,
) -> dict[str, Any]:
    config = load_json(
        ACCOUNTS_FILE,
        {"niche": "", "outlier_multiplier": 5.0, "videos_per_account": 30, "accounts": []},
    )
    target_urls = urls if urls else config.get("accounts", [])
    per_account = limit or int(config.get("videos_per_account", 30))
    threshold = multiplier or float(config.get("outlier_multiplier", 5.0))

    if not target_urls:
        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": "no_accounts",
            "message": "Add at least one channel URL to data/niche_accounts.json or pass --urls.",
            "outliers": [],
        }

    all_outliers: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for url in target_urls:
        try:
            videos = fetch_account_videos(url, limit=per_account)
            if len(videos) < 3:
                errors.append({"account": url, "error": f"Only {len(videos)} videos with view counts found."})
                continue
            median_views = statistics.median(v["views"] for v in videos)
            if median_views <= 0:
                continue
            for v in videos:
                ratio = round(v["views"] / median_views, 2)
                if ratio >= threshold:
                    all_outliers.append(
                        {
                            "account": url,
                            "title": v["title"],
                            "views": v["views"],
                            "median_views": int(median_views),
                            "multiplier": ratio,
                            "url": v["url"],
                            "duration": v["duration"],
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            errors.append({"account": url, "error": str(exc)})

    all_outliers.sort(key=lambda item: item["multiplier"], reverse=True)
    result = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "threshold_multiplier": threshold,
        "accounts_scanned": len(target_urls),
        "outliers_found": len(all_outliers),
        "errors": errors,
        "outliers": all_outliers,
    }
    save_json(OUTLIERS_FILE, result)
    return result


def add_account(url: str) -> dict[str, Any]:
    config = load_json(
        ACCOUNTS_FILE,
        {"niche": "", "outlier_multiplier": 5.0, "videos_per_account": 30, "accounts": []},
    )
    accounts = config.setdefault("accounts", [])
    if url not in accounts:
        accounts.append(url)
        save_json(ACCOUNTS_FILE, config)
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan niche accounts for viral outlier videos.")
    parser.add_argument("--urls", nargs="*", help="Override channel/profile URLs to scan.")
    parser.add_argument("--add-account", help="Add a channel/profile URL to data/niche_accounts.json.")
    parser.add_argument("--limit", type=int, default=None, help="Videos per account (default 30).")
    parser.add_argument("--multiplier", type=float, default=None, help="Outlier threshold vs median (default 5.0).")
    args = parser.parse_args()

    if args.add_account:
        cfg = add_account(args.add_account)
        print(json.dumps({"added": args.add_account, "total_accounts": len(cfg["accounts"])}, indent=2))
        return 0

    result = scan_outliers(urls=args.urls, limit=args.limit, multiplier=args.multiplier)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
