#!/usr/bin/env python3
"""
studio_bot.py — Standalone Creative Director Telegram Bot

Token: @Automatichiggsfeildvideo_bot
Run:   python3.11 studio_bot.py

Commands:
  /start   - Welcome
  /studio  - Start full video pipeline (brief → images → videos → final cut)
  /cancel  - Reset

Pipeline:
  1. 5 brief questions via chat
  2. LLM generates shot list → approval buttons
  3. Storyboard images via Pollinations.ai → approve each
  4. Videos via Higgsfield browser → approve each
  5. ffmpeg stitch → final MP4 sent to Telegram
"""
import asyncio
import logging
import os
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import requests
from dotenv import load_dotenv
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ── Config ───────────────────────────────────────────────────────────────────

_ENV = Path(__file__).parent / ".env"
load_dotenv(_ENV, override=True)

BOT_TOKEN          = os.getenv("TELEGRAM_BOT_TOKEN", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL   = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
POLLINATIONS_BASE  = "https://image.pollinations.ai/prompt"

logging.basicConfig(
    format="%(asctime)s [studio] %(levelname)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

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


# ── Image gen (Pollinations — free, instant) ─────────────────────────────────

def _img_url(prompt: str) -> str:
    enc = urllib.parse.quote(prompt)
    return f"{POLLINATIONS_BASE}/{enc}?width=768&height=1344&nologo=true&model=flux"


# ── Video gen (Higgsfield browser) ───────────────────────────────────────────

def _download(url: str, suffix: str) -> Path:
    tmp = Path(tempfile.mktemp(suffix=suffix))
    r = requests.get(url, stream=True, timeout=180)
    r.raise_for_status()
    with open(tmp, "wb") as f:
        for chunk in r.iter_content(65536):
            f.write(chunk)
    return tmp


def _gen_video_sync(prompt: str) -> str | None:
    try:
        from higgsfield_browser import BrowserVideoGenerator
        gen = BrowserVideoGenerator(headless=True)
        url = gen.generate(prompt=prompt, model="dop-turbo")
        if not url:
            return None
        local = _download(url, ".mp4")
        return str(local)
    except Exception as e:
        log.error("[video] browser gen failed: %s", e)
        return None


async def _gen_video(prompt: str) -> str | None:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _gen_video_sync, prompt)


# ── Stitch ───────────────────────────────────────────────────────────────────

def _stitch(paths: list[Path], output: Path) -> bool:
    lst = Path(tempfile.mktemp(suffix=".txt"))
    lst.write_text("\n".join(f"file '{p}'" for p in paths))
    fade_out = max(len(paths) * 4 - 2, 1)
    grade = (
        "curves=r='0/0 0.08/0.04 0.92/0.96 1/1'"
        ":g='0/0 0.08/0.03 0.92/0.91 1/0.96'"
        ":b='0/0 0.08/0.02 0.92/0.87 1/0.90',"
        "eq=contrast=1.15:brightness=-0.04:saturation=0.82,vignette=PI/3.5"
    )
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-vf",
        f"{grade},"
        f"scale=1080:1920:force_original_aspect_ratio=decrease,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,fps=24,"
        f"fade=t=in:st=0:d=0.8,fade=t=out:st={fade_out}:d=1.5",
        "-c:v", "libx264", "-preset", "fast", "-crf", "16",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(output),
    ]
    r = subprocess.run(cmd, capture_output=True, timeout=300)
    lst.unlink(missing_ok=True)
    return r.returncode == 0


# ── Brief questions ──────────────────────────────────────────────────────────

QUESTIONS = [
    ("product",  "🎬 *What's the product or brand?*\n_e.g. iPhone 15 Pro Max with influnexus branding_"),
    ("goal",     "🎯 *What's the goal?*\n_awareness / launch / demo / leads_"),
    ("audience", "👥 *Who's the audience?*\n_e.g. 18–25 tech-savvy creators_"),
    ("vibe",     "✨ *Vibe / reference?*\n_e.g. Apple luxury product film, dark cinematic_"),
    ("avoid",    "🚫 *Anything to NEVER show?*\n_faces, white backgrounds, competitors — or type 'nothing'_"),
]


# ── Commands ─────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 *influnexus Creative Director Bot*\n\n"
        "I turn your idea into a cinematic product video — all inside Telegram.\n\n"
        "• /studio — start a new video project\n"
        "• /cancel — reset\n\n"
        "Send /studio to begin.",
        parse_mode="Markdown",
    )


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("🔄 Reset. Send /studio to start a new project.")


async def cmd_studio(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    ctx.user_data.update({
        "step": "brief_0",
        "brief": {},
        "images": [],
        "videos": [],
    })
    await update.message.reply_text(
        "🎬 *Creative Director Mode*\n\n"
        "Full pipeline in Telegram:\n"
        "Brief → Shot List → Storyboard → Videos → Final Cut\n\n"
        "5 quick questions to start 👇",
        parse_mode="Markdown",
    )
    await asyncio.sleep(0.3)
    _, q = QUESTIONS[0]
    await update.message.reply_text(q, parse_mode="Markdown")


# ── Text handler ─────────────────────────────────────────────────────────────

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    step = ctx.user_data.get("step", "")
    if not step.startswith("brief_"):
        return

    idx   = int(step.split("_")[1])
    field, _ = QUESTIONS[idx]
    ctx.user_data["brief"][field] = update.message.text.strip()

    nxt = idx + 1
    if nxt < len(QUESTIONS):
        ctx.user_data["step"] = f"brief_{nxt}"
        _, q = QUESTIONS[nxt]
        await update.message.reply_text(q, parse_mode="Markdown")
    else:
        await _do_brief(update, ctx)


# ── Stage 1: Brief + shot list ───────────────────────────────────────────────

async def _do_brief(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    b = ctx.user_data["brief"]
    await update.message.reply_text("⏳ Writing creative brief and shot list...")

    prompt = f"""You are a world-class creative director for cinematic product videos.

Output TWO sections only:

SECTION 1 — BRIEF (2-3 sentences):
Visual world, emotional arc, one continuity rule.

SECTION 2 — SHOT LIST:
Exactly 6 shots, each line in this exact format:
SHOT 01 | Shot Name | One-sentence visual description

Inputs:
- Product: {b.get('product')}
- Goal: {b.get('goal')}
- Audience: {b.get('audience')}
- Vibe: {b.get('vibe')}
- Never show: {b.get('avoid')}

Rules: dark luxury, cinematic, black backgrounds, no people, no text overlays.
Output ONLY the two sections. Nothing else."""

    try:
        raw = _llm(prompt)
    except Exception as e:
        await update.message.reply_text(f"❌ LLM error: {e}\nTry /studio again.")
        return

    ctx.user_data["raw_brief"] = raw

    shots = []
    for line in raw.splitlines():
        if line.strip().upper().startswith("SHOT"):
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 3:
                shots.append({"num": parts[0], "name": parts[1], "desc": parts[2]})

    if not shots:
        await update.message.reply_text("⚠️ Couldn't parse shots. Try /studio again.")
        return

    ctx.user_data["shots"] = shots
    brief_text = raw.split("SHOT 01")[0].strip()[:500] if "SHOT 01" in raw else raw[:500]
    shot_lines = "\n".join(f"*{s['num']}* — {s['name']}\n_{s['desc']}_" for s in shots)

    await update.message.reply_text(
        f"📋 *Brief*\n\n{brief_text}\n\n---\n\n🎬 *Shot List ({len(shots)} shots)*\n\n{shot_lines}",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Approve — Generate Images", callback_data="approve_shots"),
            InlineKeyboardButton("🔄 Redo", callback_data="redo_shots"),
        ]]),
    )
    ctx.user_data["step"] = "await_shot_approval"


# ── Stage 2: Storyboard images ───────────────────────────────────────────────

async def _do_images(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot   = ctx.bot
    shots = ctx.user_data["shots"]
    b     = ctx.user_data["brief"]
    style = (
        f"Dark luxury cinematic product photography. Pure black background. "
        f"Dramatic rim lighting. No people. No text. "
        f"Vibe: {b.get('vibe', 'premium cinematic')}. 4K editorial quality."
    )

    await bot.send_message(chat_id, f"🖼 Generating {len(shots)} storyboard images...")

    images = []
    for i, shot in enumerate(shots):
        url = _img_url(f"{shot['desc']}. {style}")
        images.append({"idx": i, "url": url, "approved": None})
        try:
            await bot.send_photo(
                chat_id, url,
                caption=f"*{shot['num']} — {shot['name']}*\n_{shot['desc']}_",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ Keep", callback_data=f"img_ok_{i}"),
                    InlineKeyboardButton("❌ Skip", callback_data=f"img_skip_{i}"),
                ]]),
            )
        except Exception as e:
            log.warning("send photo %d failed: %s", i, e)
            await bot.send_message(
                chat_id,
                f"*{shot['num']} — {shot['name']}*\n[View image]({url})",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ Keep", callback_data=f"img_ok_{i}"),
                    InlineKeyboardButton("❌ Skip", callback_data=f"img_skip_{i}"),
                ]]),
            )
        await asyncio.sleep(0.8)

    ctx.user_data["images"] = images
    ctx.user_data["step"] = "await_image_approvals"
    await bot.send_message(chat_id, f"👆 Tap ✅ Keep or ❌ Skip for each image.")


# ── Stage 3: Videos ──────────────────────────────────────────────────────────

async def _do_videos(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot     = ctx.bot
    images  = ctx.user_data["images"]
    shots   = ctx.user_data["shots"]
    b       = ctx.user_data["brief"]
    approved = [img for img in images if img["approved"] is True]

    if not approved:
        await bot.send_message(chat_id, "⚠️ No images approved. Use /studio to restart.")
        return

    style = (
        f"Cinematic product film. Dark luxury. Black background. "
        f"No people. Slow cinematic camera movement. 24fps. "
        f"Vibe: {b.get('vibe', 'premium')}."
    )
    await bot.send_message(
        chat_id,
        f"🎬 Generating {len(approved)} videos via Higgsfield...\n"
        f"_Each clip takes 3–6 min. I'll send them as they finish._",
        parse_mode="Markdown",
    )

    videos = []
    for img in approved:
        shot = shots[img["idx"]]
        vid_prompt = f"{shot['desc']}. {style}"
        await bot.send_message(chat_id,
            f"⏳ *{shot['num']} — {shot['name']}*...", parse_mode="Markdown")

        local = await _gen_video(vid_prompt)
        entry = {"idx": img["idx"], "local": local, "approved": None}
        videos.append(entry)

        if local:
            try:
                with open(local, "rb") as f:
                    await bot.send_video(
                        chat_id, f,
                        caption=f"*{shot['num']} — {shot['name']}*",
                        parse_mode="Markdown",
                        supports_streaming=True,
                        reply_markup=InlineKeyboardMarkup([[
                            InlineKeyboardButton("✅ Use it", callback_data=f"vid_ok_{img['idx']}"),
                            InlineKeyboardButton("❌ Skip",  callback_data=f"vid_skip_{img['idx']}"),
                        ]]),
                    )
            except Exception as e:
                log.warning("send video failed: %s", e)
                entry["approved"] = True
        else:
            await bot.send_message(chat_id,
                f"⚠️ *{shot['num']}* failed — skipping.", parse_mode="Markdown")
            entry["approved"] = False

    ctx.user_data["videos"] = videos
    ctx.user_data["step"] = "await_video_approvals"

    pending = [v for v in videos if v["approved"] is None]
    if not pending:
        await _do_stitch(chat_id, ctx)
    else:
        await bot.send_message(chat_id, "👆 Tap ✅ Use it or ❌ Skip for each clip.")


# ── Stage 4: Stitch + send ───────────────────────────────────────────────────

async def _do_stitch(chat_id: int, ctx: ContextTypes.DEFAULT_TYPE):
    bot    = ctx.bot
    videos = ctx.user_data["videos"]
    b      = ctx.user_data["brief"]

    approved = [
        v for v in sorted(videos, key=lambda x: x["idx"])
        if v.get("approved") is True and v.get("local")
    ]

    if not approved:
        await bot.send_message(chat_id,
            "⚠️ No clips approved. Use /studio to start over.")
        return

    await bot.send_message(chat_id, f"✂️ Stitching {len(approved)} clips into final video...")

    out = Path(tempfile.mktemp(suffix=".mp4"))
    loop = asyncio.get_event_loop()
    ok = await loop.run_in_executor(
        None, _stitch, [Path(v["local"]) for v in approved], out
    )

    if not ok or not out.exists():
        await bot.send_message(chat_id, "❌ Stitch failed. Try /studio again.")
        return

    size = out.stat().st_size / 1_000_000
    await bot.send_message(chat_id,
        f"🎬 *Final video ready!*\n\n"
        f"Product: {b.get('product','—')}\n"
        f"Clips: {len(approved)} | {size:.1f}MB\n\n"
        f"_Add end card + music in CapCut, then post._",
        parse_mode="Markdown")

    with open(out, "rb") as f:
        await bot.send_video(chat_id, f,
            caption=f"influnexus × {b.get('product','—')} — final cut",
            supports_streaming=True)

    # Cleanup
    for v in approved:
        Path(v["local"]).unlink(missing_ok=True)
    out.unlink(missing_ok=True)

    ctx.user_data["step"] = "done"
    await bot.send_message(chat_id,
        "✅ *Done!*\n\n"
        "Next:\n"
        "• CapCut → add `influnexus` wordmark end card\n"
        "• Add dark cinematic ambient music\n"
        "• Export 1080p 24fps → post Reels / LinkedIn\n\n"
        "New project: /studio",
        parse_mode="Markdown")


# ── Callback handler ─────────────────────────────────────────────────────────

async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q    = update.callback_query
    data = q.data or ""
    await q.answer()
    chat_id = q.message.chat_id

    # Shot list
    if data == "approve_shots":
        await q.edit_message_reply_markup(None)
        asyncio.create_task(_do_images(chat_id, ctx))

    elif data == "redo_shots":
        await q.edit_message_reply_markup(None)
        ctx.user_data.update({"step": "brief_0", "brief": {}})
        _, qn = QUESTIONS[0]
        await ctx.bot.send_message(chat_id, "🔄 Starting over.\n\n" + qn, parse_mode="Markdown")

    # Images
    elif data.startswith("img_ok_"):
        idx = int(data.split("_")[-1])
        for img in ctx.user_data.get("images", []):
            if img["idx"] == idx:
                img["approved"] = True
                break
        await q.edit_message_reply_markup(None)
        if all(i["approved"] is not None for i in ctx.user_data.get("images", [])):
            asyncio.create_task(_do_videos(chat_id, ctx))

    elif data.startswith("img_skip_"):
        idx = int(data.split("_")[-1])
        for img in ctx.user_data.get("images", []):
            if img["idx"] == idx:
                img["approved"] = False
                break
        await q.edit_message_reply_markup(None)
        if all(i["approved"] is not None for i in ctx.user_data.get("images", [])):
            asyncio.create_task(_do_videos(chat_id, ctx))

    # Videos
    elif data.startswith("vid_ok_"):
        idx = int(data.split("_")[-1])
        for v in ctx.user_data.get("videos", []):
            if v["idx"] == idx:
                v["approved"] = True
                break
        await q.edit_message_reply_markup(None)
        if all(v["approved"] is not None for v in ctx.user_data.get("videos", [])):
            await _do_stitch(chat_id, ctx)

    elif data.startswith("vid_skip_"):
        idx = int(data.split("_")[-1])
        for v in ctx.user_data.get("videos", []):
            if v["idx"] == idx:
                v["approved"] = False
                break
        await q.edit_message_reply_markup(None)
        if all(v["approved"] is not None for v in ctx.user_data.get("videos", [])):
            await _do_stitch(chat_id, ctx)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start",  cmd_start))
    app.add_handler(CommandHandler("studio", cmd_studio))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Studio bot starting — @Automatichiggsfeildvideo_bot")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    _pid = Path(__file__).parent / "studio_bot.pid"
    if _pid.exists():
        old = int(_pid.read_text().strip())
        try:
            os.kill(old, 0)
            print(f"Already running (PID {old}). Kill it first or run: pkill -f studio_bot.py")
            sys.exit(1)
        except ProcessLookupError:
            pass
    _pid.write_text(str(os.getpid()))
    try:
        main()
    finally:
        _pid.unlink(missing_ok=True)
