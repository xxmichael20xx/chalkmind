"""Local Python MCP Server for the $0 Content Agent Pipeline.

Exposes the exact same deterministic functions used by the CLI scripts so any
MCP-compatible client (including Antigravity) can trigger research, strategy,
video rendering, and analytics directly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

import publish_youtube
import research_outliers
import render_short
import strategy_map
import video_tracker

mcp = MCPServer("content-agent")


@mcp.tool()
def scan_niche_outliers(
    urls: list[str] | None = None,
    limit: int = 30,
    multiplier: float = 5.0,
) -> dict[str, Any]:
    """Scan configured or supplied channel URLs for viral outlier videos vs median views."""
    return research_outliers.scan_outliers(urls=urls, limit=limit, multiplier=multiplier)


@mcp.tool()
def pick_todays_topic(style_override: str | None = None) -> dict[str, Any]:
    """Select the next unmade topic, hook, and locked visual style from data/content_map.json."""
    return strategy_map.pick_next(style_override=style_override)


@mcp.tool()
def save_hook(hook: str, category: str = "Story", source: str = "outlier", multiplier: float = 1.0) -> dict[str, Any]:
    """Save a winning opening hook into data/hook_bank.json."""
    return strategy_map.add_hook(hook=hook, category=category, source=source, multiplier=multiplier)


@mcp.tool()
def render_short_from_plan(plan_path: str) -> dict[str, Any]:
    """Render a 1080x1920 Short (.mp4), cover.png, caption.txt, and manifest.json from a plan JSON."""
    return render_short.render_from_plan(Path(plan_path).resolve())


@mcp.tool()
def record_analytics(
    slug: str,
    platform: str,
    views: int,
    shares: int = 0,
    saves: int = 0,
    follows: int = 0,
) -> dict[str, Any]:
    """Log 3-day performance metrics and compute performance ratio vs channel median."""
    return strategy_map.log_analytics(
        slug=slug,
        platform=platform,
        views=views,
        shares=shares,
        saves=saves,
        follows=follows,
    )


@mcp.tool()
def youtube_auth_status() -> dict[str, Any]:
    """Check whether YouTube Data API v3 OAuth client secret and token are configured locally."""
    return publish_youtube.auth_status()


@mcp.tool()
def publish_to_youtube(
    bundle_dir: str,
    privacy: str = "private",
    publish_at: str | None = None,
    category_id: str = "22",
) -> dict[str, Any]:
    """Upload a rendered Short bundle (video.mp4 + caption.txt) to YouTube Shorts via Data API v3."""
    return publish_youtube.upload_bundle(
        bundle_dir=bundle_dir,
        privacy=privacy,
        publish_at=publish_at,
        category_id=category_id,
    )


@mcp.tool()
def track_video_stage(slug: str, stage: str, title: str = "", bundle_dir: str = "") -> dict[str, Any]:
    """Update a video's lifecycle stage (drafted, generated, compiled, approved, published, posted)."""
    return video_tracker.update_stage(slug=slug, stage=stage, title=title, bundle_dir=bundle_dir)


@mcp.tool()
def record_posted_url(slug: str, platform: str, url: str, mark_done: bool = False) -> dict[str, Any]:
    """Record a live post URL (youtube, tiktok, instagram, facebook) and auto-mark posted when complete."""
    return video_tracker.mark_posted(slug=slug, platform=platform, url=url, mark_done=mark_done)


@mcp.tool()
def get_video_tracker(slug: str | None = None) -> dict[str, Any]:
    """Return full lifecycle timeline and posted URLs from data/video_tracker.json."""
    return video_tracker.get_status(slug=slug)


if __name__ == "__main__":
    mcp.run()
