# Chalk Mind — 30-Day Launch Plan & Daily Roadmap

**Brand:** Chalk Mind — *How Everything Works, Drawn In Chalk*
**Goal:** Publish 30 faceless 9:16 Shorts in 30 days across YouTube Shorts, TikTok, Instagram Reels, and Facebook Reels at `$0` spend, identify winning topic pillars, then unlock Phase 2 (10+ min 16:9 compilations + automated publishing).

---

## Daily Routine (~15–20 mins/day)

1. **Generate (5 mins):** In Antigravity, type: `Run content-agent to make today's Short`
2. **QC & Approve (3 mins):** Watch `output/<timestamp>_<slug>/final/video.mp4`, confirm smooth motion + clear captions, click **Approve**.
3. **Cross-Post to All 4 Platforms (5 mins):** Upload `final/video.mp4` + paste `final/caption.txt` to:
   - YouTube Shorts (`@ChalkMind-f4p`)
   - TikTok (`@chalkmind`)
   - Instagram Reels (`@chalkmind.mike`)
   - Facebook Reels (Chalk Mind)
4. **Pin 1 Engagement Comment (1 min):** *"What everyday thing should I draw in chalk next?"*
5. **Log 3-Day Metrics (2 mins, starting Day 4):** Record views, shares, saves, and follows for the video from 3 days ago via `record_analytics`.

---

## 30-Day Milestones

### Week 1 (Days 1–7): Ship & Validate Format
- **Day 1 (Today):** Upload Video #1 (`five-second-memory-trick`) across all 4 platforms.
- **Days 2–6:** Produce & upload the 5 queued viral outlier Shorts from `data/content_map.json`:
  1. `why-wind-turbines-have-three-blades` (Everyday Engineering)
  2. `what-happens-if-you-eat-moldy-food` (Human Body & Science)
  3. `what-if-you-just-keep-digging` (Earth & Space)
  4. `why-the-moons-orbit-is-weird` (Earth & Space)
  5. `why-dirt-roads-get-washboards` (Everyday Engineering)
- **Day 7:** Optional polish — drop 1–2 royalty-free ambient `.mp3` tracks into `assets/music/` and re-scan `research_outliers.py` for Week 2 topics.

### Week 2 (Days 8–14): Scale to 2/Day & Double Down on Top Pillar
- Scale cadence from 1/day to **2 Shorts/day** (spaced 8–12 hours apart, e.g. 9:00 AM + 7:00 PM) from fresh `data/outliers.json` + viewer comment requests.
- **Day 14 Review:** Check `data/analytics.json`. Keep the top 2 performing pillars; cut any pillar averaging < 50% of your median views.

### Weeks 3–4 (Days 15–30): Consistency & Scale Prep
- Publish 1 Short/day (hit **30 total Shorts** by Day 30).
- Test 1–2 slightly longer Shorts (**61–75s**) to prep for TikTok Creator Rewards eligibility.
- **Day 30 Gate (Unlock Phase 2 if any Short crosses 10K+ views or steady growth):**
  - Stitch your top 8–10 chalk explanations into your first **10–15 min 16:9 YouTube video** (*"How 10 Everyday Things Actually Work — Drawn In Chalk"*).
  - Connect YouTube Data API v3 (`scripts/publish_youtube.py --auth`) and daily `/schedule` cron.
