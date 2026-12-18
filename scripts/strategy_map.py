"""Strategy, Hook Bank, Content Map & Analytics Manager.

Implements the Hook Agent, Strategy Agent, Style Selector, and 3-Day Analytics
feedback loop from the Content Agent workflow.
"""

from __future__ import annotations

import argparse
import json
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
HOOK_BANK_FILE = DATA_DIR / "hook_bank.json"
CONTENT_MAP_FILE = DATA_DIR / "content_map.json"
STYLES_FILE = DATA_DIR / "styles.json"
ANALYTICS_FILE = DATA_DIR / "analytics.json"


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def add_hook(hook: str, category: str, source: str = "manual", multiplier: float = 1.0) -> dict[str, Any]:
    bank = load_json(HOOK_BANK_FILE, {"hooks": []})
    entry = {
        "id": f"hk-{uuid.uuid4().hex[:6]}",
        "hook": hook.strip(),
        "category": category,
        "source": source,
        "multiplier": multiplier,
        "used": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    bank["hooks"].append(entry)
    save_json(HOOK_BANK_FILE, bank)
    return entry


def add_topic(
    slug: str,
    topic: str,
    pillar: str,
    style: str = "stick-figures",
    hook_id: str | None = None,
) -> dict[str, Any]:
    cmap = load_json(CONTENT_MAP_FILE, {"topics": []})
    if any(t["slug"] == slug for t in cmap["topics"]):
        raise ValueError(f"Topic slug '{slug}' already exists in content_map.json")
    entry = {
        "slug": slug,
        "topic": topic.strip(),
        "pillar": pillar.strip(),
        "status": "candidate",
        "style": style,
        "hook_id": hook_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    cmap["topics"].append(entry)
    save_json(CONTENT_MAP_FILE, cmap)
    return entry


def pick_next(style_override: str | None = None) -> dict[str, Any]:
    cmap = load_json(CONTENT_MAP_FILE, {"topics": []})
    bank = load_json(HOOK_BANK_FILE, {"hooks": []})
    styles = load_json(STYLES_FILE, {"styles": {}})["styles"]

    candidates = [t for t in cmap["topics"] if t.get("status") == "candidate"]
    if not candidates:
        return {"status": "empty", "message": "No candidate topics left. Run research or add-topic."}

    chosen = candidates[0]
    hook_obj = next((h for h in bank["hooks"] if h["id"] == chosen.get("hook_id")), None)
    if hook_obj is None:
        unused_hooks = [h for h in bank["hooks"] if not h.get("used")]
        hook_obj = unused_hooks[0] if unused_hooks else None

    style_key = style_override or chosen.get("style") or "stick-figures"
    style_obj = styles.get(style_key) or next(iter(styles.values()))

    return {
        "status": "ready",
        "topic": chosen,
        "hook": hook_obj,
        "style_key": style_key,
        "style": style_obj,
        "made_count": sum(1 for t in cmap["topics"] if t.get("status") == "made"),
        "remaining_candidates": len(candidates) - 1,
    }


def mark_made(slug: str, output_dir: str = "") -> dict[str, Any]:
    cmap = load_json(CONTENT_MAP_FILE, {"topics": []})
    bank = load_json(HOOK_BANK_FILE, {"hooks": []})
    updated = None
    for topic in cmap["topics"]:
        if topic["slug"] == slug:
            topic["status"] = "made"
            topic["made_at"] = datetime.now(timezone.utc).isoformat()
            if output_dir:
                topic["output_dir"] = output_dir
            updated = topic
            if topic.get("hook_id"):
                for h in bank["hooks"]:
                    if h["id"] == topic["hook_id"]:
                        h["used"] = True
            break
    if updated is None:
        raise ValueError(f"Topic slug '{slug}' not found in content_map.json")
    save_json(CONTENT_MAP_FILE, cmap)
    save_json(HOOK_BANK_FILE, bank)
    return updated


def log_analytics(
    slug: str,
    platform: str,
    views: int,
    shares: int = 0,
    saves: int = 0,
    follows: int = 0,
) -> dict[str, Any]:
    store = load_json(ANALYTICS_FILE, {"entries": []})
    existing_views = [e["views"] for e in store["entries"] if e.get("platform") == platform and e.get("views", 0) > 0]
    baseline = statistics.median(existing_views) if existing_views else views
    ratio = round(views / baseline, 2) if baseline > 0 else 1.0

    entry = {
        "slug": slug,
        "platform": platform,
        "views": views,
        "shares": shares,
        "saves": saves,
        "follows": follows,
        "vs_normal": ratio,
        "logged_at": datetime.now(timezone.utc).isoformat(),
    }
    store["entries"].append(entry)
    save_json(ANALYTICS_FILE, store)
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Hook Bank, Content Map, and Analytics.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_hook = sub.add_parser("add-hook")
    p_hook.add_argument("--hook", required=True)
    p_hook.add_argument("--category", choices=["Story", "Myth", "Question", "Contrarian"], default="Story")
    p_hook.add_argument("--source", default="manual")
    p_hook.add_argument("--multiplier", type=float, default=1.0)

    p_topic = sub.add_parser("add-topic")
    p_topic.add_argument("--slug", required=True)
    p_topic.add_argument("--topic", required=True)
    p_topic.add_argument("--pillar", required=True)
    p_topic.add_argument("--style", default="stick-figures")
    p_topic.add_argument("--hook-id", default=None)

    p_pick = sub.add_parser("pick-next")
    p_pick.add_argument("--style", default=None)

    p_made = sub.add_parser("mark-made")
    p_made.add_argument("--slug", required=True)
    p_made.add_argument("--output-dir", default="")

    p_ana = sub.add_parser("log-analytics")
    p_ana.add_argument("--slug", required=True)
    p_ana.add_argument("--platform", choices=["instagram", "tiktok", "youtube"], required=True)
    p_ana.add_argument("--views", type=int, required=True)
    p_ana.add_argument("--shares", type=int, default=0)
    p_ana.add_argument("--saves", type=int, default=0)
    p_ana.add_argument("--follows", type=int, default=0)

    args = parser.parse_args()
    if args.cmd == "add-hook":
        res = add_hook(args.hook, args.category, args.source, args.multiplier)
    elif args.cmd == "add-topic":
        res = add_topic(args.slug, args.topic, args.pillar, args.style, args.hook_id)
    elif args.cmd == "pick-next":
        res = pick_next(args.style)
    elif args.cmd == "mark-made":
        res = mark_made(args.slug, args.output_dir)
    else:
        res = log_analytics(args.slug, args.platform, args.views, args.shares, args.saves, args.follows)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
