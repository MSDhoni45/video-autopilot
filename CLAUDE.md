# Video Autopilot

## Default Creative Skill

**`prompts/creative_director_skill.md`** is the source of truth for all storyboard, image prompt, and video prompt generation.

For every new campaign request:
1. Build `ProjectBrief`
2. Build `ScriptLock`
3. Build `CharacterBible` / `ProductBible` / `EnvironmentBible` if needed
4. Build `StoryboardSpec`
5. Build `SceneImagePromptSpec` per scene
6. Wait for Telegram image approval
7. Build `SceneVideoPromptSpec` from approved images
8. Wait for Telegram video approval
9. Return final delivery summary

All prompts must be premium, realistic, ad-safe, continuity-locked, and professionally directable.
Do not generate raw prompts without passing through this skill structure.
Approved images become canon for video prompts.
Telegram is the approval surface — not Claude chat.

---

## Project Summary
Telegram-driven AI video generation + publishing pipeline. User sends a text prompt (or image/link) via Telegram → bot generates a brief → generates images → generates video → user approves → posts to LinkedIn + Instagram automatically.

Owner: Rohit Kumar (Influnexus). Python 3.11. Runs on macOS ARM via launchd.

---

## Active Features
- **Telegram bot** (`telegram_bot.py`) — full interactive flow with inline keyboard approval
- **Brief generation** — LLM decomposes topic into cinematic brief (camera, palette, motion)
- **Image generation** — Playwright browser automation on higgsfield.ai (Soul, Nano-Banana)
- **Video generation** — Higgsfield API (DOP-Turbo, DOP, Kling 2.5/2.6/3.0, Seedance 2.0, Veo 3)
- **Credit tracker** (`credits.py`) — local `.credits.json`, 6000/month cap, per-model cost log
- **LinkedIn posting** — native video upload via LinkedIn API (`linkedin_video_client.py`)
- **Instagram posting** — Reels via Graph API (`instagram_client.py`)
- **Visuals-first mode** — `/visuals` command: skip brief, go straight to image model picker
- **Reference input** — send photo or IG/YT/TikTok link → bot decodes style and builds prompt

---

## Tech Stack
| Layer | Tool |
|-------|------|
| Language | Python 3.11 (`/Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11`) |
| Telegram | `python-telegram-bot >= 21.0`, asyncio |
| LLM | OpenRouter → `anthropic/claude-sonnet-4.5` (also direct Anthropic key in .env) |
| Image gen | Higgsfield browser automation via Playwright + persistent Chrome profile |
| Video gen | Higgsfield REST API (`higgsfield_client.py`) |
| Social posting | LinkedIn API v2, Instagram Graph API |
| Scheduling | launchd (macOS) — `POST_HOURS=3,11` UTC |
| Deps | `anthropic`, `requests`, `python-dotenv`, `apscheduler`, `playwright`, `python-telegram-bot` |

---

## Folder Structure
```
video-autopilot/
├── telegram_bot.py          # Main bot — all Telegram handlers + state machine (1300+ lines)
├── pipeline.py              # Headless pipeline (no Telegram, for scheduled runs)
├── content_generator.py     # LLM prompt/brief/caption generation via Anthropic
├── higgsfield_client.py     # Higgsfield video API (REST) + model registry
├── higgsfield_image.py      # Higgsfield image gen via Playwright browser automation
├── higgsfield_browser.py    # Playwright browser automation for video gen (fallback)
├── instagram_client.py      # Instagram Graph API — post Reels
├── linkedin_video_client.py # LinkedIn API — native video upload
├── linkedin_auth.py         # OAuth2 token refresh helper
├── credits.py               # Local credit tracker (.credits.json)
├── telegram_notifier.py     # Simple send/approval (used by pipeline.py)
├── brief_generator.py       # Brief decomposition helper
├── prompt_library.py        # Curated prompt templates
├── visuals_first.py         # Entry point for /visuals flow
├── credits.py               # Higgsfield credit budget tracker
├── main.py                  # Scheduler entry point (launchd target)
├── calibrate_selectors.py   # Dev tool: recalibrate Playwright selectors
├── discover_main.py / discover_ui.py  # Dev tools: UI discovery for Higgsfield
├── generated_images/        # Downloaded image files (gitignored)
├── generated_videos/        # Downloaded video files (gitignored)
├── screenshots/             # Playwright debug screenshots (gitignored)
├── .higgsfield_profile/     # Persistent Chrome profile — Higgsfield login (gitignored)
├── .env                     # All secrets (gitignored)
└── .credits.json            # Credit usage log (gitignored)
```

---

## .env Variables
```
HIGGSFIELD_API_KEY
HIGGSFIELD_MODE          # "browser" (Playwright) or "api"
ANTHROPIC_API_KEY        # direct key (often empty — use OPENROUTER)
OPENROUTER_API_KEY
OPENROUTER_MODEL         # default: anthropic/claude-sonnet-4.5
INSTAGRAM_ACCESS_TOKEN
INSTAGRAM_ACCOUNT_ID
LINKEDIN_CLIENT_ID
LINKEDIN_CLIENT_SECRET
LINKEDIN_ACCESS_TOKEN
LINKEDIN_PERSON_URN
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
CONTENT_NICHE            # e.g. "AI video production agency targeting brands..."
POST_HOURS               # UTC hours for scheduled auto-posts (e.g. "3,11")
SKIP_TELEGRAM            # "true" to bypass approval in pipeline.py
SKIP_INSTAGRAM           # "true" to skip IG post
SKIP_LINKEDIN            # "true" to skip LinkedIn post
```

**Critical gotcha:** Shell exports empty `ANTHROPIC_API_KEY` from Claude Desktop. Always use `load_dotenv(override=True)` or OpenRouter key will be ignored.

---

## Bot Flow (Current)
```
User message / photo / link
  → on_text / on_photo / on_document
    → _handle_text / _handle_link
      → brief generation (LLM)
        → _present_briefs (show 3 brief options)
          → user picks brief
            → [optional] refine prompt
              → _ask_image_model (Soul / Nano-Banana / Flux*)
                → _generate_images_step (4 images via Playwright)
                  → user picks image
                    → _ask_model (video model picker)
                      → _ask_batch_count
                        → _generate_video_step
                          → _ask_platforms (LinkedIn / Instagram / Both)
                            → _post_to_platforms → done
```

---

## Image Models (`higgsfield_image.py`)
| Key | Higgsfield slug | Status |
|-----|----------------|--------|
| `soul` | `soul` | ✅ working |
| `nano-banana` | `nano-banana-pro` | ✅ working |
| `flux-dev` | `soul` (placeholder) | ⚠️ needs real slug |
| `flux-schnell` | `soul` (placeholder) | ⚠️ needs real slug |
| `flux-pro` | `soul` (placeholder) | ⚠️ needs real slug |

## Video Models (`higgsfield_client.py`)
| Key | Slug | Credits (est.) |
|-----|------|---------------|
| `dop_turbo` | `dop-turbo` | 50 |
| `dop` | `dop` | 100 |
| `kling_2_5` | `kling-2.5` | 150 |
| `kling_2_6` | `kling-2.6` | 200 |
| `kling_3_0` | `kling-3.0` | 250 |
| `seedance_2_0` | `seedance-2.0` | 120 |
| `veo_3` | `veo-3` | 300 |

---

## Known Issues
1. **Flux image slugs** — `flux-dev/schnell/pro` all route to Soul. Real slugs unverified. Run `discover_main.py` after login to calibrate.
2. **Playwright selector drift** — Higgsfield UI updates break `PROMPT_SELECTORS` / `GENERATE_SELECTORS`. Run `calibrate_selectors.py` to fix.
3. **Headless blocked** — Higgsfield uses Datadome + Cloudflare. Browser must run headful (window can be minimized). Cannot run fully headless.
4. **Stale backups** — `telegram_bot.py.bak`, `.old_full_backup`, `.pre_multiscene`, `.save` all in root. Safe to delete once stable.
5. **Credit costs are estimates** — `COSTS` dict in `credits.py` is best-guess. Calibrate against real Higgsfield dashboard.
6. **LinkedIn URN** — `.env` has `LINKEDIN_PERSON_URN=urn:li:person:None` — must be set to real URN or video post fails silently.

---

## Next TODOs
- [ ] **Multi-scene flow** — LLM decomposes prompt into N scenes → per-scene image+video gen → single approve → post all
- [ ] **Camera enrichment per scene** — add angle/motion/zoom to each scene prompt automatically
- [ ] **Verify Flux image slugs** — check higgsfield.ai/ai/image for real model query params
- [ ] **Fix LINKEDIN_PERSON_URN** — set real URN in .env
- [ ] **Delete stale bot backups** — `.bak`, `.old_full_backup`, `.pre_multiscene`, `.save`
- [ ] **Calibrate credit costs** — update COSTS dict after real runs

---

## Naming Conventions
- Files: `snake_case.py`
- Functions: `snake_case`, async functions prefixed with `async def`, private helpers prefixed `_`
- Telegram callback data: `action_name` or `action_name_detail` (e.g. `imgmodel_soul`, `model_dop_turbo`, `platform_both`)
- State keys in `ctx.user_data`: `snake_case` strings (e.g. `image_model`, `model_key`, `video_url`)
- Environment skip flags: `SKIP_<SERVICE>` = `"true"` (e.g. `SKIP_INSTAGRAM`)
- Generated file names: `{type}_{timestamp}.{ext}` (e.g. `video_20260426_083000.mp4`)
