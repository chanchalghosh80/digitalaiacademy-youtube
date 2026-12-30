# Tech & AI YouTube Automation Suite (100% Free Stack)

End-to-end automated pipeline for **both YouTube Shorts (1080×1920)** and **Long-form videos (1920×1080)** in the **Tech & AI** niche—covering topic discovery, content calendar, script generation, neural voiceover, word-highlighted captions, visuals, high-CTR thumbnails, FFmpeg rendering, and YouTube Data API v3 upload/analytics.

Works **out of the box with zero API keys**. Optional free-tier keys upgrade scripts (Gemini / Ollama) and stock B-roll (Pexels).

## Quick Start

```powershell
# 1. Discover trending Tech & AI topics (RSS + Hacker News, offline curated fallback)
python cli.py ideas --limit 10

# 2. Generate a weekly Shorts + Long-form publishing calendar
python cli.py calendar --days 7

# 3. Build a YouTube Short (9:16) end-to-end
python cli.py build --format short --topic "Why AI Agents Are Replacing Traditional Apps"

# 4. Build a Long-form video (16:9) end-to-end
python cli.py build --format long --topic "How Local LLMs Run Fast on Everyday Laptops"

# 5. Check queue & built outputs
python cli.py status
```

Each build writes to `output/<video_id>/`:
- `final.mp4` — H.264/AAC video with burned-in captions + subtle royalty-free ambient music bed
- `thumbnail.png` — 1280×720 high-contrast Tech & AI thumbnail
- `captions.srt` — YouTube closed-caption file
- `captions.ass` — styled caption source (active-word cyan highlight for Shorts)
- `chapters.txt` — timestamped YouTube chapters (auto-appended to long-form description)
- `metadata.json` — upload-ready title, description, tags, privacy, and synthetic-media disclosure flag

## Workflow Stages

```text
queue/ideas/  →  queue/drafts/  →  queue/ready/  →  queue/published/
```

## Optional Free Upgrades (`.env`)

Copy `.env.example` to `.env` to unlock upgrades (still free):
- **`GEMINI_API_KEY`** — dynamic scripts using Google AI Studio free tier (`gemini-3.5-flash-lite`)
- **`OLLAMA_HOST` / `OLLAMA_MODEL`** — 100% local, offline LLM scripts via Ollama
- **`PEXELS_API_KEY`** — automatic free HD portrait/landscape stock video B-roll per scene

## Voiceover Stack (Automatic Fallback)
1. **`edge-tts`** (default) — free Microsoft neural voice with exact word-level timestamps
2. **Windows SAPI** (offline fallback) — automatic local voice synthesis when offline

## YouTube Upload, Scheduling & Analytics Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a project.
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Configure OAuth consent screen (External, add your Google account as a Test User).
4. Create **OAuth client ID → Desktop app**, download JSON, and save it to `credentials/client_secrets.json`.
5. Run:

```powershell
# Upload privately first (recommended for human review)
python cli.py upload --metadata output/<video_id>/metadata.json --privacy private

# Schedule automatic publishing (ISO UTC)
python cli.py upload --metadata output/<video_id>/metadata.json --publish-at 2026-12-31T14:00:00Z

# Pull last 28 days of channel analytics
python cli.py analytics --days 28

# Export recent comments for review
python cli.py comments --max 20
```

> **Note:** New unaudited Google Cloud API projects restrict uploads to private/testing status until verified. Default quota is 10,000 units/day (~6 uploads/day at 1,600 units each). Always keep `contains_synthetic_media: true` when disclosing AI-assisted content per YouTube policy.

## Monetization & Growth Checklist
- Always review drafts privately before publishing.
- Customize `config.yaml` with your own channel name, colors, and voice.
- Pair strong first-3-second hooks with specific, original commentary—avoid mass-posting repetitive slides.
- Review `analytics` weekly and feed winning topics back into your `calendar`.
