# Chalk Mind — Project Rules (`content-agent`)

## Auto-Log Posted Shareable Links
- Whenever the user pastes live/shareable video links (`youtube.com`/`youtu.be`, `facebook.com`, `tiktok.com`, `instagram.com`), immediately log each link into `data/video_tracker.json` without asking first via:
  - MCP `record_posted_url(slug, platform, url)` or CLI `.\.venv\Scripts\python.exe scripts\video_tracker.py post --slug <slug> --platform <platform> --url "<url>"`.
- Target the newest unposted/in-progress video slug unless the user names a different slug.
- Deduplicate repeated links for the same platform and report any missing platform(s). Once all 4 platforms are logged, confirm `stage: "posted"`.
- Note Facebook share links (`/share/...` or `/reel/...`) map to platform `facebook`.

## Auto-Refresh Visual Dashboard
- **Auto-Log All Stats Inputs (Screenshots, Meta CSVs, or Pasted Numbers — No Confirmation Needed):** Whenever the user uploads stats screenshots (YT Studio, Meta Business Suite, TikTok Studio, IG Insights), shares Meta Business Suite `.csv` export path(s), OR pastes raw stat numbers, immediately run `.\.venv\Scripts\python.exe scripts\sync_all_stats.py` (passing `--csv "<path>"` for every shared CSV, and upserting screenshot/pasted numbers into `data/analytics.json` with zero duplicate `(slug, platform)` rows) — even if paired with a question like *"is the dashboard outdated?"*.
- After every compiled Short, approval, logged posted URL, CSV export, pasted stat number, or stats screenshot update, ALWAYS regenerate BOTH `ChalkMind_Stats_Snapshot.pdf` (via `scripts/sync_all_stats.py`) AND the full all-video `chalkmind_dashboard.html` (via `chalkmind-dashboard`, listing ALL posted videos from live JSON state — never a truncated snippet) and link both in chat.
- **Post-Upload Channel Review (`chalkmind-channel-review`):** On weekly reviews or after batch stats updates, run `chalkmind-channel-review` to separate Click/Hook vs Content/Retention failures, recommend live `<= 60`-char title/cover swaps, emit `1 Stop / 1 Keep / 1 +10% Fix`, and queue 5 winner-cloned ideas (`>= 7/10`).
- **PDF-First Reports & Roadmaps:** Always deliver Chalk Mind roadmaps, growth audits, and analytics reports as visual `.pdf` files with inline charts and KPI tables via the global `pdf-report` skill instead of plain `.md` files.

## Data-Proven Winning Playbook & Hard-Skip Filter (`data/winning_playbook.json`)
- **Always read `data/winning_playbook.json` before pitching, scoring, or scripting any new episode.** Archive every REA audit under `research/YYYY-MM-DD_*.md` + visual `.pdf` and update `data/winning_playbook.json` whenever new patterns emerge.
- **Proven Winner DNA (20-Episode Proof — 8.5× IG Surge):**
  1. **Single Tangible Object Lock:** Stay 100% locked onto ONE physical everyday object viewers have seen or touched from second 0 to end — never glue 2 topics together.
  2. **Visual `"Why does it do that?"` Paradox Hook:** Anchor the everyday object in the first 6 words (`<= 16` words), capped live titles `<= 55` chars, with immediate motion on Frame 0 to lift YouTube Shorts CTR.
  3. **100% Chalkboard-Blueprint HyperFrames (`65–75s`, 9 beats, `hf_test/assets/chalk_stage.js`):** Unlocks TikTok `> 60s` Rewards, stays under FB/IG `90s` boost cap, and drove `1,017` avg IG across `#16–#18` (`Washboards 1,315 IG #1`, `Storms 1,206 IG #2`).
  4. **Core Winning Pillars:** Prioritize *Hidden Engineering* (`456` avg IG) & *Everyday Engineering* (`444` avg IG), balanced with object-locked *Chalk Myths* (`259` avg IG) and everyday-sensation *Inside Your Body* (`Health Science +1,000%+`).
- **Hard-Skip Filter (Reject Even If High TikTok Content Gap Volume):**
  - **Earth & Space / Astronomy** (`24` avg IG = `19×` worse than Engineering; `6.1s` FB watch).
  - **History / Biography / Dark History** (`Titanic` hit channel-worst `3.7s` FB watch).
  - **Abstract Math / Definitions / Invisible Lab-Only Tech** (`EUV` got `2` IG; `Unit Systems` caused instant confusion).
  - **Memes / Seasonal Trends / Meta-Tags** (`2027/2026 trends`, `Alight Motion`, `fyp`, `Oulfit`, `eadits`, `trading`, `The war`).

## Brand Defaults
- Brand: **Chalk Mind** — *How Everything Works, Drawn In Chalk*
- Standard Platform Order (publish packs, dashboards, tables, replies): **YouTube → Facebook → TikTok → Instagram**.
- Render defaults: `1080x1920`, `en-US-BrianNeural` (`-2%`, Recap Runic v3.0 `natural_v2`: em-dash `. ` breath pause, WordBoundary dead-silence trim, 4-scene paragraph grouping, post-TTS breath audit) -> **Mike RVC B2** single-pass `batch-infer` (`mike_voice.pth`, `pitch=0`, `index_rate=0.40`, `protect=0.45`, `rmvpe`, `recap-runic` EQ, `-14 LUFS`), `chalk_ambient_warm.mp3` (`0.14` + `0.70s` fade), Top-Left seamless watermark, `BICUBIC` + `UnsharpMask` + `-crf 18` (`-maxrate 7M -bufsize 14M`, ~18–26 MB). Clean `build/` after user approval.
- **Sweet Spot (A/B Proven):** `45–55s` (`+263%` FB reach vs shorter cuts), calm `"Why..."` myth-curiosity hook + `chalk_ambient_warm.mp3` (beat darker hooks + `pulse`: `47.9%`/`52.1%` vs `30.0%` 3s hold).
- **5 Brand Signatures:** (1) White=Myth / Gold=Truth chalk grammar; (2) recurring mascot with gold 4-point spark; (3) calm myth-curiosity + warm BGM; (4) save-worthy Chalk Recap final frame; (5) 3 pillars (*Chalk Myths*, *Hidden Engineering*, *Inside Your Body*).
- **Hybrid Flow Clips:** Animate ~half the scenes evenly spaced (e.g. `0, 2, 4` of `7`) using day/slot prefix `dXX_YY_scene_ZZ.png` / `dXX_YY_scene_ZZ.mp4` (e.g. `d08_01_scene_00.mp4`, set `"clip_prefix": "dXX_YY"` in `plan.json`; `render_short.py` auto-detects prefixed and plain names). Always present prompts using the canonical Stage 2 `<animate id="dXX_YY_scene_ZZ" source="dXX_YY_scene_ZZ.png" output="dXX_YY_scene_ZZ.mp4" priority="PRIORITY_VIDEO">` Wave-of-6 XML contract (`GLOBAL_AGENTS.md` Rule 2.8) with `TARGET COLLECTION: "<slug>"`, `SOURCE COLLECTION`, full Windows paths, clickable `file:///` links, next duration UP, and anti-morph locked-camera wording.
- **HyperFrames 3D/SVG Hybrid Clips ($0 Local — Primary for Technical/Diagram/Recap Beats):** Author silent `1080x1920` `30fps` HTML/SVG/Three.js scenes in `hf_test/compositions/` (keep focal art inside `y: 260..1260` so watermark `y=140` and `.ass` karaoke `y=1480` never collide; load Three.js via CDN ESM; use `svgOrigin` on SVG GSAP tweens; pull 3D cameras back for narrow 9:16 FOV; zero audio/watermark/captions) and render drop-in `clips/dXX_YY_scene_ZZ.mp4` via `.\.venv\Scripts\python.exe hf_test\render_clip.py --scene compositions/<file>.html --duration <next_up_sec> --out <clip_mp4>`. Extract and Vision-QC 1 frame per clip via `read_file` before compiling, and delete temporary episode `hf_test/compositions/dXX_*.html` after archiving clips into the bundle.
- **Fact-Check Gate (`content-fact-check`):** Before generating frames, audit every script claim, absolute (`always`/`never`/`only`), and real-world counterexample via `search_web`. Scope wording, include real-world exceptions (spoken or caption/pinned comment), and save `fact_check.md` in the episode bundle.
- **Retention Editor & Packaging Gates:** After `content-fact-check` and before `image-generator`, run the adversarial Retention Editor (`content-video-factory` Step `1c`: cut repetition, fix 3–5 weakest lines, verify 12–15s twist). In `chalkmind-publish-pack`, output `<= 60`-char Top-3 + A/B YouTube titles and 3-concept CTR cover/thumbnail briefs.
- **YPP Anti-Rejection ("Several-in-a-Row" Test):** Vary opening framing, visual gags, and sentence structures every episode — never recycle one rigid template. Use distinct researched angles and natural voice pacing. Never put an em-dash (`—`) right after `"Follow"`.
- **Evergreen Closing Remark & Follow Pull:** Use a 2-sentence closer: (1) punchy Beat 0 callback, (2) value-driven swappable follow CTA (*"Follow Chalk Mind for the hidden engineering you walk past every day."* — rotate wording for YPP; never name tomorrow's topic; never place `—` right after `"Follow"`).
- **Debate-First Pinned Comment:** Line 1 = punchy `<= 15`-word A-or-B debate question; Line 2 = brief `fact_check.md` caveat + next-topic prompt. Never bury the question under a long footnote.
- AI disclosure label: **OFF** (stylised 2D chalk stickman diagrams).

## Autonomous Daily Flow (No Hand-Holding Needed)
- On `start day X` / `run content-agent`: auto-track `drafted` -> `generated` -> `compiled` -> `approved`, auto-refill queue if `< 3` candidates, flag any `>= 3d` posted videos missing `analytics.json`, generate + print `PUBLISH_PACK.md` inline upon approval, sync `content_map.json` + `video_tracker.json` + `manifest.json` in lockstep, and refresh `chalkmind_dashboard.html`.
- Cadence: Week 1 (Days 1–7) = 1 Short/day; Week 2+ (Day 8+) = 2 Shorts/day spaced 8–12 hours apart.
- Git protocol: `origin/master` via SSH (`git@github.com-personal:xxmichael20xx/chalkmind.git`); always ask via `ask_question` before committing or pushing.
