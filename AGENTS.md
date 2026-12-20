# Chalk Mind — Project Rules (`content-agent`)

## Auto-Log Posted Shareable Links
- Whenever the user pastes live/shareable video links (`youtube.com`/`youtu.be`, `tiktok.com`, `instagram.com`, `facebook.com`), immediately log each link into `data/video_tracker.json` without asking first via:
  - MCP `record_posted_url(slug, platform, url)` or CLI `.\.venv\Scripts\python.exe scripts\video_tracker.py post --slug <slug> --platform <platform> --url "<url>"`.
- Target the newest unposted/in-progress video slug unless the user names a different slug.
- Deduplicate repeated links for the same platform and report any missing platform(s). Once all 4 platforms are logged, confirm `stage: "posted"`.
- Note Facebook share links (`/share/...` or `/reel/...`) map to platform `facebook`.

## Auto-Refresh Visual Dashboard
- After every compiled Short, approval, logged posted URL, or analytics update, immediately run `chalkmind-dashboard` to regenerate `chalkmind_dashboard.html` from live JSON state (`data/video_tracker.json`, `data/analytics.json`, `data/content_map.json`, `data/brand_channels.json`, `assets/music/`) and link it in chat.

## Brand Defaults
- Brand: **Chalk Mind** — *How Everything Works, Drawn In Chalk*
- Render defaults: `1080x1920`, `en-US-BrianNeural` (`-8%`), `chalk_ambient_warm.mp3` (`0.14`), Top-Left seamless watermark, `BICUBIC` + `UnsharpMask` + `-crf 18` (`-maxrate 7M -bufsize 14M`, ~16–22 MB). Clean `build/` after user approval.
- AI disclosure label: **OFF** (stylised 2D chalk stickman diagrams).

## Autonomous Daily Flow (No Hand-Holding Needed)
- On `start day X` / `run content-agent`: auto-track `drafted` -> `generated` -> `compiled` -> `approved`, auto-refill queue if `< 3` candidates, flag any `>= 3d` posted videos missing `analytics.json`, generate + print `PUBLISH_PACK.md` inline upon approval, sync `content_map.json` + `video_tracker.json` + `manifest.json` in lockstep, and refresh `chalkmind_dashboard.html`.
- Cadence: Week 1 (Days 1–7) = 1 Short/day; Week 2+ (Day 8+) = 2 Shorts/day spaced 8–12 hours apart.
- Git protocol: `origin/master` via SSH (`git@github.com-personal:xxmichael20xx/chalkmind.git`); always ask via `ask_question` before committing or pushing.
