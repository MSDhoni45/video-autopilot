"""
studio_pipeline.py — Telegram Creative Director Pipeline

/studio command: brief → shot list → images → videos → stitch → send
Images: Pollinations.ai (free, instant, no key)
Videos: Higgsfield browser automation (existing proven path)
LLM:    OpenRouter (existing)
Stitch: ffmpeg
"""
import asyncio
import logging
import os
import subprocess
import tempfile
import urllib.parse
from pathlib import Path

import requests
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

load_dotenv(Path(__file__).parent / ".env", override=True)

log = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL   = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
POLLINATIONS_BASE  = "https://image.pollinations.ai/prompt"

# ── LLM ─────────────────────────────────────────────────────────────────────

def _llm(prompt: str) -> str:
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
        json={
            "model": OPENROUTER_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 1500,
            "temperature": 0.7,
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


# ── Image generation (Pollinations.ai — free, no key) ────────────────────────

def _pollinations_url(prompt: str) -> str:
    """Return a Pollinations image URL for the given prompt. Instant, free."""
    encoded = urllib.parse.quote(prompt)
    return f"{POLLINATIONS_BASE}/{encoded}?width=768&height=1344&nologo=true&model=flux"


def _download(url: str, suffix: str) -> Path:
    tmp = Path(tempfile.mktemp(suffix=suffix))
    r = requests.get(url, stream=True, timeout=120)
    r.raise_for_status()
    with open(tmp, "wb") as f:
        for chunk in r.iter_content(65536):
            f.write(chunk)
    return tmp


# ── Video generation (Higgsfield browser) ────────────────────────────────────

async def _generate_video_browser(prompt: str) -> str | None:
    """
    Run Higgsfield browser generator in a thread pool (blocking Playwright call).
    Returns local file path or None on failure.
    """
    loop = asyncio.get_event_loop()

    def _run():
        try:
            from higgsfield_browser import BrowserVideoGenerator
            gen = BrowserVideoGenerator(headless=True)
            url = gen.generate(prompt=prompt, model="dop-turbo")
            if not url:
                return None
            local = _download(url, ".mp4")
            return str(local)
        except Exception as e:
            log.error("[studio] browser video gen failed: %s", e)
            return None

    return await loop.run_in_executor(None, _run)


# ── Stitch ───────────────────────────────────────────────────────────────────

def _stitch_videos(video_paths: list[Path], output: Path) -> bool:
    concat_file = Path(tempfile.mktemp(suffix=".txt"))
    concat_file.write_text("\n".join(f"file '{p}'" for p in video_paths))
    n = len(video_paths)
    fade_out_start = max(n * 4 - 2, 1)
    grade = (
        "curves=r='0/0 0.08/0.04 0.92/0.96 1/1'"
        ":g='0/0 0.08/0.03 0.92/0.91 1/0.96'"
        ":b='0/0 0.08/0.02 0.92/0.87 1/0.90',"
        "eq=contrast=1.15:brightness=-0.04:saturation=0.82,vignette=PI/3.5"
    )
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-vf",
        f"{grade},"
        f"scale=1080:1920:force_original_aspect_ratio=decrease,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,fps=24,"
        f"fade=t=in:st=0:d=0.8,fade=t=out:st={fade_out_start}:d=1.5",
        "-c:v", "libx264", "-preset", "fast", "-crf", "16",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(output),
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    concat_file.unlink(missing_ok=True)
    return result.returncode == 0


# ── Brief questions ──────────────────────────────────────────────────────────

BRIEF_QUESTIONS = [
    ("product",  "🎬 *What's the product or brand?*\n_(e.g. iPhone 15 Pro Max with influnexus branding)_"),
    ("goal",     "🎯 *What's the goal?*\n_(awareness / launch / demo / leads)_"),
    ("audience", "👥 *Who's the audience?*\n_(e.g. 18–25 tech-savvy creators)_"),
    ("vibe",     "✨ *Vibe / reference?*\n_(e.g. Apple luxury product film, dark cinematic)_"),
    ("avoid",    "🚫 *Anything to NEVER show?*\n_(faces, white backgrounds, competitor logos — or 'nothing')_"),
]


# ── /studio entry point ──────────────────────────────────────────────────────

async def cmd_studio(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["studio_step"] = "brief_0"
    ctx.user_data["studio_brief"] = {}
    ctx.user_data["studio_images"] = []
    ctx.user_data["studio_videos"] = []

    await update.message.reply_text(
        "🎬 *Creative Director Mode*\n\n"
        "Full pipeline — right here in Telegram:\n"
        "Brief → Shot List → Storyboard → Videos → Final Cut\n\n"
        "5 quick questions to start.",
        parse_mode="Markdown",
    )
    await asyncio.sleep(0.4)
    _, question = BRIEF_QUESTIONS[0]
    await update.message.reply_text(question, parse_mode="Markdown")


# ── Text message router ──────────────────────────────────────────────────────

async def studio_on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    step = ctx.user_data.get("studio_step", "")
    if not step.startswith("brief_"):
        return False

    idx = int(step.split("_")[1])
    field, _ = BRIEF_QUESTIONS[idx]
    ctx.user_data["studio_brief"][field] = update.message.text.strip()

    next_idx = idx + 1
    if next_idx < len(BRIEF_QUESTIONS):
        ctx.user_data["studio_step"] = f"brief_{next_idx}"
        _, question = BRIEF_QUESTIONS[next_idx]
        await update.message.reply_text(question, parse_mode="Markdown")
    else:
        await _generate_brief_and_shots(update, ctx)
    return True


# ── Stage 1: Brief + shot list ───────────────────────────────────────────────

async def _generate_brief_and_shots(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    brief = ctx.user_data["studio_brief"]
    await update.message.reply_text("⏳ Writing creative brief and shot list...")

    llm_prompt = f"""You are a world-class creative director for cinematic product videos.

Based on this brief, output TWO sections:

SECTION 1 — BRIEF (2-3 sentences max):
Visual world, emotional arc, one continuity rule.

SECTION 2 — SHOT LIST:
Exactly 6 shots. Each on its own line in this exact format:
SHOT 01 | Shot Name | One-sentence description of what happens visually

Brief inputs:
- Product: {brief.get('product')}
- Goal: {brief.get('goal')}
- Audience: {brief.get('audience')}
- Vibe: {brief.get('vibe')}
- Never show: {brief.get('avoid')}

Style: dark luxury, cinematic product film. No people. No white backgrounds. Pure black or near-black backgrounds only.

Output ONLY the two sections. No extra text."""

    try:
        raw = _llm(llm_prompt)
    except Exception as e:
        await update.message.reply_text(f"❌ LLM error: {e}\nTry /studio again.")
        return

    ctx.user_data["studio_raw_brief"] = raw

    # Parse shots
    shots = []
    for line in raw.splitlines():
        if line.strip().upper().startswith("SHOT"):
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 3:
                shots.append({
                    "num": parts[0].strip(),
                    "name": parts[1].strip(),
                    "desc": parts[2].strip(),
                })

    if not shots:
        await update.message.reply_text("⚠️ Couldn't parse shot list. Try /studio again.")
        return

    ctx.user_data["studio_shots"] = shots

    brief_section = raw.split("SHOT 01")[0].strip() if "SHOT 01" in raw else raw[:400]
    shot_lines = "\n".join(f"*{s['num']}* — {s['name']}\n_{s['desc']}_" for s in shots)

    msg = (
        f"📋 *Brief*\n\n{brief_section}\n\n"
        f"---\n\n"
        f"🎬 *Shot List ({len(shots)} shots)*\n\n{shot_lines}"
    )
    kb = [[
        InlineKeyboardButton("✅ Approve — Generate Images", callback_data="studio_approve_shots"),
        InlineKeyboardButton("🔄 Redo", callback_data="studio_redo_shots"),
    ]]
    await update.message.reply_text(
        msg, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb),
    )
    ctx.user_data["studio_step"] = "studio_awaiting_shot_approval"


# ── Stage 2: Generate storyboard images (Pollinations) ──────────────────────

async def _generate_images(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot    = ctx.bot
    shots  = ctx.user_data["studio_shots"]
    brief  = ctx.user_data["studio_brief"]
    style  = (
        f"Dark luxury cinematic product photography. Pure black background. "
        f"Dramatic rim lighting. No people. No text. Vibe: {brief.get('vibe', 'premium')}. "
        f"4K, editorial quality."
    )

    await bot.send_message(chat_id,
        f"🖼 Generating {len(shots)} storyboard images...",
        parse_mode="Markdown")

    images = []
    for i, shot in enumerate(shots):
        img_prompt = f"{shot['desc']}. {style}"
        url = _pollinations_url(img_prompt)
        images.append({
            "shot_idx": i,
            "url": url,
            "approved": None,
            "prompt": img_prompt,
        })

        kb = [[
            InlineKeyboardButton("✅ Keep", callback_data=f"studio_img_ok_{i}"),
            InlineKeyboardButton("❌ Skip", callback_data=f"studio_img_skip_{i}"),
        ]]
        try:
            await bot.send_photo(
                chat_id, url,
                caption=f"*{shot['num']} — {shot['name']}*\n_{shot['desc']}_",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(kb),
            )
        except Exception as e:
            log.warning("[studio] send photo %d failed: %s", i, e)
            # Send as link fallback
            await bot.send_message(chat_id,
                f"*{shot['num']} — {shot['name']}*\n[View image]({url})",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(kb),
            )
        await asyncio.sleep(1)  # rate limit

    ctx.user_data["studio_images"] = images
    ctx.user_data["studio_step"] = "studio_awaiting_image_approvals"
    await bot.send_message(chat_id,
        f"👆 Tap ✅ Keep or ❌ Skip for each of the {len(shots)} images.")


# ── Stage 3: Generate videos (Higgsfield browser) ────────────────────────────

async def _start_video_generation(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot     = ctx.bot
    images  = ctx.user_data["studio_images"]
    shots   = ctx.user_data["studio_shots"]
    approved = [img for img in images if img.get("approved") is True]

    if not approved:
        await bot.send_message(chat_id,
            "⚠️ No images approved. Use /studio to start over.")
        return

    await bot.send_message(chat_id,
        f"🎬 Generating {len(approved)} videos via Higgsfield...\n"
        f"_Each clip takes 3-6 min. I'll send them as they finish._",
        parse_mode="Markdown")

    brief  = ctx.user_data["studio_brief"]
    style  = (
        f"Cinematic product film. Dark luxury. Black background. "
        f"No people. Slow cinematic camera movement. 24fps. "
        f"Vibe: {brief.get('vibe', 'premium')}."
    )
    videos = []

    for img in approved:
        shot = shots[img["shot_idx"]]
        vid_prompt = f"{shot['desc']}. {style}"

        await bot.send_message(chat_id, f"⏳ Generating: *{shot['num']} — {shot['name']}*...",
                               parse_mode="Markdown")

        local_path = await _generate_video_browser(vid_prompt)
        entry = {
            "shot_idx": img["shot_idx"],
            "local_path": local_path,
            "approved": None,
        }
        videos.append(entry)

        if local_path:
            kb = [[
                InlineKeyboardButton("✅ Use it", callback_data=f"studio_vid_ok_{img['shot_idx']}"),
                InlineKeyboardButton("❌ Skip", callback_data=f"studio_vid_skip_{img['shot_idx']}"),
            ]]
            try:
                with open(local_path, "rb") as f:
                    await bot.send_video(
                        chat_id, f,
                        caption=f"*{shot['num']} — {shot['name']}*",
                        parse_mode="Markdown",
                        reply_markup=InlineKeyboardMarkup(kb),
                        supports_streaming=True,
                    )
            except Exception as e:
                log.warning("[studio] send video failed: %s", e)
                entry["approved"] = True  # auto-approve if send fails
        else:
            await bot.send_message(chat_id,
                f"⚠️ *{shot['num']}* generation failed — skipping.",
                parse_mode="Markdown")
            entry["approved"] = False

    ctx.user_data["studio_videos"] = videos
    ctx.user_data["studio_step"] = "studio_awaiting_video_approvals"

    pending = [v for v in videos if v["approved"] is None]
    if not pending:
        await _stitch_and_send(chat_id, ctx)
    else:
        await bot.send_message(chat_id,
            f"👆 Tap ✅ Use it or ❌ Skip for each clip.")


# ── Stage 4: Stitch + send ───────────────────────────────────────────────────

async def _stitch_and_send(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot    = ctx.bot
    videos = ctx.user_data["studio_videos"]
    shots  = ctx.user_data["studio_shots"]
    brief  = ctx.user_data["studio_brief"]

    approved = [
        v for v in sorted(videos, key=lambda x: x["shot_idx"])
        if v.get("approved") is True and v.get("local_path")
    ]

    if not approved:
        await bot.send_message(chat_id,
            "⚠️ No videos approved. Use /studio to start a new project.")
        return

    await bot.send_message(chat_id, f"✂️ Stitching {len(approved)} clips...")

    output = Path(tempfile.mktemp(suffix=".mp4"))
    paths  = [Path(v["local_path"]) for v in approved]

    loop = asyncio.get_event_loop()
    success = await loop.run_in_executor(None, _stitch_videos, paths, output)

    if not success or not output.exists():
        await bot.send_message(chat_id, "❌ Stitch failed. Try /studio to restart.")
        return

    size_mb = output.stat().st_size / 1_000_000

    await bot.send_message(chat_id,
        f"🎬 *Final video ready!*\n\n"
        f"Product: {brief.get('product', '—')}\n"
        f"Clips: {len(approved)} | Size: {size_mb:.1f}MB\n\n"
        f"_Add end card + music in CapCut, then post._",
        parse_mode="Markdown")

    with open(output, "rb") as f:
        await bot.send_video(
            chat_id, f,
            caption=f"influnexus × {brief.get('product', '—')} — final cut",
            supports_streaming=True,
        )

    # Cleanup
    for v in approved:
        try:
            Path(v["local_path"]).unlink(missing_ok=True)
        except Exception:
            pass
    output.unlink(missing_ok=True)

    ctx.user_data["studio_step"] = "studio_done"
    await bot.send_message(chat_id,
        "✅ *Pipeline complete.*\n\n"
        "• Open CapCut → add `influnexus` wordmark end card\n"
        "• Add dark cinematic ambient music\n"
        "• Export 1080p 24fps → post to Reels / LinkedIn\n\n"
        "Start a new video: /studio",
        parse_mode="Markdown")


# ── Callback handler ─────────────────────────────────────────────────────────

async def studio_on_callback(query, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    data = query.data or ""
    if not data.startswith("studio_"):
        return False

    chat_id = query.message.chat_id
    await query.answer()

    if data == "studio_approve_shots":
        await query.edit_message_reply_markup(None)
        asyncio.create_task(_generate_images(chat_id, ctx))
        return True

    if data == "studio_redo_shots":
        await query.edit_message_reply_markup(None)
        ctx.user_data["studio_step"] = "brief_0"
        ctx.user_data["studio_brief"] = {}
        _, q = BRIEF_QUESTIONS[0]
        await ctx.bot.send_message(chat_id,
            "🔄 Starting over.\n\n" + q, parse_mode="Markdown")
        return True

    if data.startswith("studio_img_ok_"):
        idx = int(data.split("_")[-1])
        for img in ctx.user_data.get("studio_images", []):
            if img["shot_idx"] == idx:
                img["approved"] = True
                break
        await query.edit_message_reply_markup(None)
        await _check_images_done(chat_id, ctx)
        return True

    if data.startswith("studio_img_skip_"):
        idx = int(data.split("_")[-1])
        for img in ctx.user_data.get("studio_images", []):
            if img["shot_idx"] == idx:
                img["approved"] = False
                break
        await query.edit_message_reply_markup(None)
        await _check_images_done(chat_id, ctx)
        return True

    if data.startswith("studio_vid_ok_"):
        idx = int(data.split("_")[-1])
        for vid in ctx.user_data.get("studio_videos", []):
            if vid["shot_idx"] == idx:
                vid["approved"] = True
                break
        await query.edit_message_reply_markup(None)
        await _check_videos_done(chat_id, ctx)
        return True

    if data.startswith("studio_vid_skip_"):
        idx = int(data.split("_")[-1])
        for vid in ctx.user_data.get("studio_videos", []):
            if vid["shot_idx"] == idx:
                vid["approved"] = False
                break
        await query.edit_message_reply_markup(None)
        await _check_videos_done(chat_id, ctx)
        return True

    return False


async def _check_images_done(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    images = ctx.user_data.get("studio_images", [])
    if all(img["approved"] is not None for img in images):
        asyncio.create_task(_start_video_generation(chat_id, ctx))


async def _check_videos_done(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    videos = ctx.user_data.get("studio_videos", [])
    if all(v["approved"] is not None for v in videos):
        await _stitch_and_send(chat_id, ctx)
