# video-autopilot

AI short-form video pipeline — picks a topic, writes a video prompt + captions via Claude / Gemini, runs a Telegram approval gate, generates the video on Higgsfield AI, then publishes as an Instagram Reel and a LinkedIn native video.

Built by [Rohit Kumar](https://github.com/MSDhoni45) / [Influnexus](https://influnexus.com). Companion to [linkedin-autopilot](https://github.com/MSDhoni45/linkedin-autopilot) — the two share the saved Higgsfield session.

---

## What it does

- **Topic + prompt + captions** via Claude / Gemini
- **Telegram approval gate** — approve / regenerate / skip each draft
- **Higgsfield AI video generation** — API path **and** Playwright browser-automation fallback
- **Image-to-video** — pick an image first, then animate it
- **Instagram Reel posting** — `instagram_client.py`
- **LinkedIn native video posting** — OAuth2 upload
- **CLI flags** — `--once`, `--topic "<seed>"`, `SKIP_INSTAGRAM=1`, `SKIP_LINKEDIN=1`
- **Credit ledger** — `credits.py` tracks Higgsfield monthly spend, hard caps overage

---

## Architecture

```
main.py                  scheduler entry point (APScheduler)
pipeline.py              full generate → approve → post cycle
content_generator.py     topic + prompt + caption gen
higgsfield_client.py     Higgsfield API wrapper
higgsfield_browser.py    Playwright browser-automation fallback
higgsfield_image.py      image-to-video helper (shared with linkedin-autopilot)
instagram_client.py      IG Reel upload
linkedin_video_client.py LinkedIn native video upload
telegram_bot.py          approval bot (polling)
credits.py               Higgsfield credit ledger (~/.credits.json)
brief_generator.py       video brief / storyboard helper
prompt_library.py        reusable video prompt templates
scene_generator.py       multi-scene prompt builder
reel_analyzer.py         posted-reel performance analysis
reference_analyzer.py    style analysis of reference videos
```

---

## Setup

### 1. Prereqs

- macOS or Linux
- Python **3.11**
- Higgsfield account (paid plan recommended — 6000 credits/month)
- Playwright browsers: `playwright install chromium`

### 2. Install

```bash
git clone https://github.com/MSDhoni45/video-autopilot.git
cd video-autopilot
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 3. Save your Higgsfield session

```bash
python3.11 login_save.py
# Chromium opens — log into higgsfield.ai manually, then return to terminal.
# Cookies are saved to .higgsfield_state.json and used for all future runs.
```

### 4. Configure

```bash
cp .env.example .env
# fill in Anthropic / Gemini / Telegram / LinkedIn / Instagram keys
```

### 5. Run

```bash
# one cycle
python3.11 pipeline.py --once

# scheduler (foreground)
python3.11 main.py

# custom topic
python3.11 pipeline.py --once --topic "AI agents reshaping content creation"
```

### 6. Credits

```bash
python3.11 credits.py status
```

---

## Higgsfield model cost (estimates)

| Kind  | Model         | Credits |
|-------|---------------|---------|
| video | dop-turbo     | 50      |
| video | dop           | 100     |
| video | kling-2.5     | 150     |
| video | kling-2.6     | 200     |
| video | kling-3.0     | 250     |
| video | seedance-2.0  | 120     |
| video | hailuo        | 80      |
| video | veo-3         | 300     |
| video | wan-2.2       | 150     |
| image | soul          | 10      |
| image | nano-banana   | 0 (free)|
| image | flux-dev      | 15      |
| image | flux-pro      | 25      |

Calibrate against your Higgsfield dashboard after real jobs; update the `COSTS` dict in `credits.py`.

`pipeline.py` charges credits **before** generation and refunds on failure. A cap check prevents overage.

---

## License

MIT — see [LICENSE](./LICENSE).

---

## Disclaimer

Personal automation tooling open-sourced as-is. Instagram / LinkedIn / Higgsfield API usage is subject to those platforms' Terms of Service. You are responsible for compliance with rate limits, automation policies, and content rules on every platform you connect.
