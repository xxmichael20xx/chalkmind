"""Video Lifecycle Tracker (drafted -> generated -> compiled -> approved -> published -> posted).

Stores exact stage timestamps and per-platform live post URLs in data/video_tracker.json.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
TRACKER_FILE = ROOT_DIR / "data" / "video_tracker.json"
PLATFORMS = ("youtube", "tiktok", "instagram", "facebook")
STAGES = ("drafted", "generated", "compiled", "approved", "published", "posted")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_tracker() -> dict[str, Any]:
    if not TRACKER_FILE.exists():
        return {"videos": []}
    return json.loads(TRACKER_FILE.read_text(encoding="utf-8"))


def save_tracker(data: dict[str, Any]) -> None:
    TRACKER_FILE.parent.mkdir(parents=True, exist_ok=True)
    TRACKER_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _find_or_create(data: dict[str, Any], slug: str, title: str = "", bundle_dir: str = "") -> dict[str, Any]:
    for v in data["videos"]:
        if v["slug"] == slug:
            if title:
                v["title"] = title
            if bundle_dir:
                v["bundle_dir"] = bundle_dir
            return v
    entry = {
        "slug": slug,
        "title": title or slug,
        "bundle_dir": bundle_dir,
        "stage": "drafted",
        "timeline": {
            "drafted_at": now_iso(),
            "generated_at": None,
            "compiled_at": None,
            "approved_at": None,
            "published_at": None,
            "posted_at": None,
        },
        "posts": {p: {"url": None, "posted_at": None} for p in PLATFORMS},
    }
    data["videos"].append(entry)
    return entry


def update_stage(slug: str, stage: str, title: str = "", bundle_dir: str = "") -> dict[str, Any]:
    if stage not in STAGES:
        raise ValueError(f"Invalid stage '{stage}'. Must be one of: {', '.join(STAGES)}")
    data = load_tracker()
    entry = _find_or_create(data, slug=slug, title=title, bundle_dir=bundle_dir)
    entry["stage"] = stage
    entry["timeline"][f"{stage}_at"] = now_iso()
    save_tracker(data)
    return entry


def mark_posted(slug: str, platform: str, url: str, mark_done: bool = False) -> dict[str, Any]:
    if platform not in PLATFORMS:
        raise ValueError(f"Invalid platform '{platform}'. Must be one of: {', '.join(PLATFORMS)}")
    data = load_tracker()
    entry = _find_or_create(data, slug=slug)
    ts = now_iso()
    entry["posts"][platform] = {"url": url.strip(), "posted_at": ts}

    if entry["timeline"]["published_at"] is None:
        entry["timeline"]["published_at"] = ts
        entry["stage"] = "published"

    all_posted = all(entry["posts"][p]["url"] for p in PLATFORMS)
    if all_posted or mark_done:
        entry["stage"] = "posted"
        entry["timeline"]["posted_at"] = ts

    save_tracker(data)
    return entry


def get_status(slug: str | None = None) -> dict[str, Any]:
    data = load_tracker()
    if slug:
        match = next((v for v in data["videos"] if v["slug"] == slug), None)
        if not match:
            return {"found": False, "slug": slug}
        return {"found": True, "video": match}
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Track Chalk Mind video lifecycle and posted URLs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--slug", required=True)
    p_stage.add_argument("--stage", choices=STAGES, required=True)
    p_stage.add_argument("--title", default="")
    p_stage.add_argument("--bundle-dir", default="")

    p_post = sub.add_parser("post")
    p_post.add_argument("--slug", required=True)
    p_post.add_argument("--platform", choices=PLATFORMS, required=True)
    p_post.add_argument("--url", required=True)
    p_post.add_argument("--done", action="store_true", help="Mark overall status as posted even if <4 platforms.")

    p_stat = sub.add_parser("status")
    p_stat.add_argument("--slug", default=None)

    args = parser.parse_args()
    if args.cmd == "stage":
        res = update_stage(args.slug, args.stage, title=args.title, bundle_dir=args.bundle_dir)
    elif args.cmd == "post":
        res = mark_posted(args.slug, args.platform, args.url, mark_done=args.done)
    else:
        res = get_status(args.slug)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
