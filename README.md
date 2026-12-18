# Content Agent (`$0` Local Faceless Shorts Pipeline)

Local Python + Antigravity implementation of the 13-step faceless Content Agent workflow:
1. **Research & Outliers** (`scripts/research_outliers.py`) — Scans up to 10 niche channels via `yt-dlp`, computes median views, flags 5x–10x outliers into `data/outliers.json`.
2. **Hook Bank & Content Map** (`scripts/strategy_map.py`) — Stores winning hooks (`data/hook_bank.json`), deduplicates topics (`data/content_map.json`), picks today's topic + visual style (`data/styles.json`), and logs 3-day analytics (`data/analytics.json`).
3. **Video Factory + Frame Check** (`scripts/render_short.py`) — Synthesises narration + exact word timestamps via `edge-tts`, renders 1080x1920 Ken Burns clips with burned-in karaoke captions via `FFmpeg`, exports `video.mp4`, `cover.png`, `caption.txt`, `subtitles.ass`, and `manifest.json` in `output/<date>_<slug>/`.
4. **Local MCP Server** (`scripts/mcp_server.py`) — Exposes all pipeline tools via stdio MCP.

## Quick CLI Commands (Windows PowerShell)
```powershell
# Add a niche YouTube/TikTok channel and scan for outliers
.\.venv\Scripts\python.exe scripts\research_outliers.py --add-account "https://www.youtube.com/@ChannelHandle/shorts"
.\.venv\Scripts\python.exe scripts\research_outliers.py

# Pick today's unmade topic + hook + style
.\.venv\Scripts\python.exe scripts\strategy_map.py pick-next

# Render a Short from a scene plan JSON
.\.venv\Scripts\python.exe scripts\render_short.py --plan output\plan.json

# Log 3-day performance metrics
.\.venv\Scripts\python.exe scripts\strategy_map.py log-analytics --slug my-slug --platform youtube --views 15000 --shares 120 --saves 400 --follows 85
```

## Optional Background Music
Drop any royalty-free `.mp3` / `.wav` files into `assets/music/` and reference them via `"bgm_path": "assets/music/track.mp3"` in your plan JSON.
