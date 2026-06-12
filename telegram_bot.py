#!/usr/bin/env python3
"""
Video Autopilot — Smart Telegram Bot

Just send me anything:
  - A text description ("a luxury car driving through neon city")
  - An image (I'll analyze it as a reference)
  - An Instagram/YouTube/TikTok link (I'll decode the style)

I'll turn it into a video prompt, show it to you, let you tweak it,
generate the video, ask for review, then post to LinkedIn / Instagram.

Commands:
  /start    - Welcome
  /new      - Reset and start a new video
  /status   - Check API connections
  /cancel   - Cancel current flow
"""
import asyncio
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime#!/usr/bin/env python3
"""
Video Autopilot — Smart Telegram Bot

Just send me anything:
  - A text description ("a luxury car driving through neon city")
  - An image (I'll analyze it as a reference)
  - An Instagram/YouTube/TikTok link (I'll decode the style)

I'll turn it into a video prompt, show it to you, let you tweak it,
generate the video, ask for review, then post to LinkedIn / Instagram.

Commands:
  /start    - Welcome
  /new      - Reset and start a new video
  /status   - Check API connections
  /cancel   - Cancel current flow
"""
import asyncio
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV_PATH, override=True)

from telegram import (   
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,  
    MessageHandler,
    filters,
)

from dotenv import load_dotenv

_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV_PATH, override=True)

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from higgsfield_client import (
    DEFAULT_MODEL_KEY,
    DURATION_ALLOWED,
    _clamp_duration,
    download_video,
    generate_video,
    model_choices,
    resolve_model,
)
from higgsfield_browser import BrowserVideoGenerator
from instagram_client import post_reel
from studio_pipeline import (
    cmd_studio,
    studio_on_text,
    studio_on_callback,
)
from linkedin_video_client import post_video
from prompt_library import get_prompt, get_prompts, list_categories
from reference_analyzer import (
    analyze_image,
    analyze_link,
    analyze_text,
    extract_url,
    generate_caption,
    is_url,
    refine_prompt,
)
from brief_generator import (
    briefs_from_text,
    briefs_from_image,
    briefs_from_link,
    refine_brief,
)
from higgsfield_image import (
    BrowserImageGenerator,
    DEFAULT_IMAGE_MODEL,
    list_image_models,
)
from reel_analyzer import analyze_reel
from doc_analyzer import briefs_from_document
from visuals_first import brief_from_image as brief_from_picked_image
import credits as credits_mod
from scene_generator import decompose_to_scenes, enrich_cinematic_prompt
from video_generator import topic_to_brief_and_scenes, _upload_image, _submit_video, _poll_video

REEL_HOSTS = (
    "instagram.com/reel",
    "instagram.com/p/",
    "tiktok.com/",
    "youtube.com/shorts",
    "youtu.be/",
)


def _is_reel_url(url: str) -> bool:
    u = url.lower()
    return any(h in u for h in REEL_HOSTS)

HERE = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("bot")
_logs_dir = os.path.join(HERE, "logs")
os.makedirs(_logs_dir, exist_ok=True)
_fh = logging.FileHandler(os.path.join(_logs_dir, "bot.log"))
_fh.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(levelname)s: %(message)s"))
logging.getLogger().addHandler(_fh)

VIDEOS_DIR = os.path.join(HERE, "generated_videos")
os.makedirs(VIDEOS_DIR, exist_ok=True)

AUTHORIZED_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def _authorized(update: Update) -> bool:
    if not AUTHORIZED_CHAT_ID:
        return True
    return str(update.effective_chat.id) == AUTHORIZED_CHAT_ID


# State stored per user in ctx.user_data:
#   stage: "idle" | "awaiting_refinement" | "video_ready" | "picking_platforms"
#   prompt: current video prompt
#   video_path: local file path
#   video_url: hosted URL


# ── Commands ────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update):
        return
    ctx.user_data.clear()
    ctx.user_data["stage"] = "idle"

    await update.message.reply_text(
        "🎬 *Hicksville — Higgsfield Video Bot*\n\n"
        "Send me:\n"
        "• A *text idea* (e.g. \"luxury villa in Goa, monsoon mood\")\n"
        "• An *image* as reference\n"
        "• A *reel URL* (IG / TikTok / YT Shorts — I download + analyze frames)\n"
        "• A *document* (.eml / .pdf / .txt) — I extract idea\n"
        "• `/visuals <idea>` — visuals-first: generate image, then derive brief\n\n"
        "Flow:\n"
        "1. I draft *4 distinct briefs*\n"
        "2. You pick one (or refine/regenerate)\n"
        "3. Pick image model (Soul / Nano Banana / Flux) → 4 images\n"
        "4. Pick image → pick video model (Kling / Seedance / DOP / Veo 3…)\n"
        "5. Approve → post to IG Reel + LinkedIn\n\n"
        "*Commands:*\n"
        "/visuals <idea> — visuals-first mode\n"
        "/prompts — preset prompt library\n"
        "/credits — credit status\n"
        "/new — start fresh\n"
        "/status — check connections\n"
        "/cancel — cancel current flow",
        parse_mode="Markdown",
    )


async def cmd_prompts(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Show preset prompt categories."""
    if not _authorized(update):
        return

    categories = list_categories()
    keyboard = []
    row = []
    for key, label in categories:
        row.append(InlineKeyboardButton(label, callback_data=f"cat_{key}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")])

    await update.message.reply_text(
        "📚 *Prompt Library*\n\nPick a category:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log.info("[/new] handler hit — chat_id=%s authorized=%s", update.effective_chat.id, _authorized(update))
    if not _authorized(update):
        return
    ctx.user_data.clear()
    ctx.user_data["stage"] = "idle"
    await update.message.reply_text(
        "✨ Fresh start! Send me a text idea, image, or link to get going."
    )


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update):
        return
    ctx.user_data.clear()
    ctx.user_data["stage"] = "idle"
    await update.message.reply_text("⛔ Cancelled. Send me something new whenever you're ready.")


async def cmd_credits(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update):
        return
    s = credits_mod.status()
    bar_full = int(s["pct_used"] / 5)
    bar = "▓" * bar_full + "░" * (20 - bar_full)
    await update.message.reply_text(
        f"💳 *Higgsfield Credits — {s['month']}*\n\n"
        f"`{bar}`\n"
        f"Used:      {s['used']} / {s['cap']}  ({s['pct_used']}%)\n"
        f"Remaining: {s['remaining']}\n"
        f"Jobs this month: {s['jobs']}\n\n"
        f"_Costs calibrated from COSTS dict in credits.py._",
        parse_mode="Markdown",
    )


async def cmd_visuals(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Visuals-first: skip briefs, go straight to image gen, derive brief from picked image."""
    if not _authorized(update):
        return
    idea = " ".join(ctx.args) if ctx.args else ""
    if not idea:
        await update.message.reply_text(
            "🎨 *Visuals-first*\n\n"
            "Usage: `/visuals <your idea>`\n\n"
            "Example: `/visuals cinematic villa in Goa at golden hour, cinematic wide shot`\n\n"
            "I skip briefs, generate 4 images first. You pick one → I derive "
            "the treatment + video prompt from that frame.",
            parse_mode="Markdown",
        )
        return
    ctx.user_data.clear()
    ctx.user_data["stage"] = "idle"
    ctx.user_data["mode"] = "visuals_first"
    ctx.user_data["source_kind"] = "text"
    ctx.user_data["source_text"] = idea
    ctx.user_data["image_prompt"] = idea
    ctx.user_data["prompt"] = idea
    await update.message.reply_text(
        f"🎨 Visuals-first mode\n\nIdea: _{idea}_\n\nPick image model:",
        parse_mode="Markdown",
    )
    await _ask_image_model(update.message, ctx)


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update):
        return
    hf = "✅" if os.getenv("HIGGSFIELD_API_KEY") else "❌"
    cl = "✅" if os.getenv("ANTHROPIC_API_KEY") else "❌"
    li = "✅" if os.getenv("LINKEDIN_ACCESS_TOKEN") else "❌"
    ig = "✅" if os.getenv("INSTAGRAM_ACCESS_TOKEN") else "❌"
    mode = os.getenv("HIGGSFIELD_MODE", "browser").upper()
    cookies = "✅" if os.path.exists(os.path.join(os.path.dirname(__file__), ".higgsfield_state.json")) else "❌ (run --login)"

    await update.message.reply_text(
        f"*Status:*\n\n"
        f"Higgsfield: {hf} (mode: {mode})\n"
        f"Browser cookies: {cookies}\n"
        f"Claude: {cl}\n"
        f"LinkedIn: {li}\n"
        f"Instagram: {ig}\n\n"
        f"Chat ID: `{update.effective_chat.id}`",
        parse_mode="Markdown",
    )


# ── Smart message router ────────────────────────────────────────────────────

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Route any text message based on current stage."""
    if not _authorized(update):
        return

    # Studio pipeline takes priority if active
    if await studio_on_text(update, ctx):
        return

    stage = ctx.user_data.get("stage", "idle")
    text = update.message.text.strip()

    if stage == "awaiting_refinement":
        await _refine_existing_prompt(update, ctx, text)
        return

    if stage == "awaiting_brief_refinement":
        await _refine_existing_brief(update, ctx, text)
        return

    if stage == "awaiting_video_duration":
        try:
            secs = int(text.strip())
            if secs <= 0:
                raise ValueError("must be positive")
        except ValueError:
            await update.message.reply_text("❌ Enter a positive integer, e.g. 5, 10, 15:")
            return

        model_slug = resolve_model(ctx.user_data.get("video_model", DEFAULT_MODEL_KEY))
        allowed = DURATION_ALLOWED.get(model_slug)
        clamped = _clamp_duration(model_slug, secs)

        ctx.user_data["video_duration"] = clamped
        ctx.user_data["stage"] = "idle"

        log.info("[viduration] requested=%ds clamped=%ds model=%s", secs, clamped, model_slug)

        if clamped != secs and allowed:
            await update.message.reply_text(
                f"⚠️ {model_slug} only allows {allowed}s — using {clamped}s instead."
            )
        else:
            await update.message.reply_text(f"⏱ Duration set to {clamped}s")

        await _ask_batch_count(update.message, ctx)
        return

    if stage == "awaiting_scene_edit":
        chat_id = ctx.user_data.get("scene_edit_chat_id", update.effective_chat.id)
        scene_idx = ctx.user_data.get("scene_edit_idx")
        state = _story_state.get(chat_id)
        if state is None or scene_idx is None or scene_idx >= len(state["scenes"]):
            await update.message.reply_text("⚠️ Session expired. Run /story again.")
            ctx.user_data["stage"] = "idle"
            return
        state["scenes"][scene_idx]["image_prompt"] = text
        ctx.user_data["stage"] = "idle"
        await update.message.reply_text(
            f"✅ Scene {scene_idx + 1} prompt updated.\n\n"
            f"New prompt: {text}\n\n"
            "Use 🖼 Gen Image on that scene card to regenerate.",
        )
        return

    # Idle stage — generate briefs
    if is_url(text):
        await _handle_link(update, ctx, text)
    else:
        await _handle_text(update, ctx, text)


async def on_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """User sent an image — generate briefs anchored on it."""
    if not _authorized(update):
        return

    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text("🖼 Analyzing reference + drafting briefs...")

    photo = update.message.photo[-1]  # highest resolution
    user_note = update.message.caption or ""

    try:
        file = await ctx.bot.get_file(photo.file_id)
        image_bytes = bytes(await file.download_as_bytearray())
        briefs = await asyncio.to_thread(briefs_from_image, image_bytes, "image/jpeg", user_note, 4)
    except Exception as e:
        await update.message.reply_text(f"❌ Brief generation failed: {e}")
        return

    ctx.user_data["source_kind"] = "image"
    ctx.user_data["source_image_bytes"] = image_bytes
    ctx.user_data["source_note"] = user_note
    await _present_briefs(update.message, ctx, briefs)


async def _handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str):
    """Turn user's text description into N briefs."""
    log.info("[handle_text] prompt received: %r", text[:80])
    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text("🧠 Drafting creative briefs...")

    try:
        briefs = await asyncio.to_thread(briefs_from_text, text, 4)
    except Exception as e:
        await update.message.reply_text(f"❌ Brief generation failed: {e}")
        return

    ctx.user_data["source_kind"] = "text"
    ctx.user_data["source_text"] = text
    await _present_briefs(update.message, ctx, briefs)


async def _handle_link(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str):
    """Analyze a social media link and draft briefs."""
    url = extract_url(text)
    user_note = text.replace(url, "").strip()

    await update.message.chat.send_action(ChatAction.TYPING)

    # Reel URL → real frame analysis
    if _is_reel_url(url):
        await update.message.reply_text(
            f"🎞 *Reel detected* — downloading + extracting frames...\n`{url}`",
            parse_mode="Markdown",
        )
        try:
            briefs, frames = await asyncio.to_thread(analyze_reel, url, user_note, 4)
        except Exception as e:
            await update.message.reply_text(f"❌ Reel analysis failed: {str(e)[:300]}")
            return

        # Send extracted frames preview
        if frames:
            from telegram import InputMediaPhoto
            try:
                media = []
                for i, p in enumerate(frames[:5]):
                    with open(p, "rb") as f:
                        media.append(InputMediaPhoto(
                            media=f.read(),
                            caption="🔍 Extracted frames" if i == 0 else None,
                        ))
                await update.message.reply_media_group(media=media)
            except Exception as e:
                log.error(f"frame preview failed: {e}")

        ctx.user_data["source_kind"] = "reel"
        ctx.user_data["source_url"] = url
        ctx.user_data["source_note"] = user_note
        ctx.user_data["source_reel_frames"] = frames
        await _present_briefs(update.message, ctx, briefs)
        return

    # Non-reel link — URL-only inference
    await update.message.reply_text(f"🔗 Analyzing {url} and drafting briefs...")
    try:
        briefs = await asyncio.to_thread(briefs_from_link, url, user_note, 4)
    except Exception as e:
        await update.message.reply_text(f"❌ Brief generation failed: {e}")
        return

    ctx.user_data["source_kind"] = "link"
    ctx.user_data["source_url"] = url
    ctx.user_data["source_note"] = user_note
    await _present_briefs(update.message, ctx, briefs)


async def on_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """User uploaded a document (.eml / .pdf / .txt / .md) — derive briefs."""
    if not _authorized(update):
        return

    doc = update.message.document
    if not doc:
        return
    name = doc.file_name or "upload.bin"
    ext = os.path.splitext(name)[1].lower()
    if ext not in (".eml", ".pdf", ".txt", ".md", ".rtf"):
        await update.message.reply_text(
            f"⚠️ Unsupported file type `{ext}`. Send .eml / .pdf / .txt / .md.",
            parse_mode="Markdown",
        )
        return

    user_note = update.message.caption or ""
    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text(f"📎 Parsing `{name}` and drafting briefs...", parse_mode="Markdown")

    try:
        file = await ctx.bot.get_file(doc.file_id)
        tmp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".doc_cache")
        os.makedirs(tmp_dir, exist_ok=True)
        local = os.path.join(tmp_dir, f"{doc.file_id}_{name}")
        await file.download_to_drive(local)
        briefs = await asyncio.to_thread(briefs_from_document, local, user_note, 4)
    except Exception as e:
        await update.message.reply_text(f"❌ Doc brief failed: {str(e)[:300]}")
        return

    ctx.user_data["source_kind"] = "document"
    ctx.user_data["source_doc_path"] = local
    ctx.user_data["source_note"] = user_note
    await _present_briefs(update.message, ctx, briefs)


async def _refine_existing_prompt(update: Update, ctx: ContextTypes.DEFAULT_TYPE, changes: str):
    """User sent refinement instructions for a prompt — apply and re-show."""
    current = ctx.user_data.get("prompt", "")
    if not current:
        await update.message.reply_text("No active prompt. Send me a new idea, image, or link.")
        ctx.user_data["stage"] = "idle"
        return

    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text("✏️ Applying your changes...")

    try:
        new_prompt = await asyncio.to_thread(refine_prompt, current, changes)
    except Exception as e:
        await update.message.reply_text(f"❌ Refinement failed: {e}")
        return

    await _present_prompt(update, ctx, new_prompt)


async def _refine_existing_brief(update: Update, ctx: ContextTypes.DEFAULT_TYPE, changes: str):
    """User sent refinement instructions for a selected brief."""
    current = ctx.user_data.get("selected_brief")
    if not current:
        await update.message.reply_text("No active brief. Send a new idea to start.")
        ctx.user_data["stage"] = "idle"
        return

    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text("✏️ Updating brief...")

    try:
        new_brief = await asyncio.to_thread(refine_brief, current, changes)
    except Exception as e:
        await update.message.reply_text(f"❌ Refinement failed: {e}")
        return

    ctx.user_data["selected_brief"] = new_brief
    ctx.user_data["stage"] = "idle"
    await _present_single_brief(update.message, ctx, new_brief)


# ── Brief review ────────────────────────────────────────────────────────────

def _brief_card(b: dict, idx: int) -> str:
    return (
        f"{idx+1}. {b.get('title','(untitled)')}\n"
        f"{b.get('hook','')}\n\n"
        f"{b.get('treatment','')}\n\n"
        f"🎥 {b.get('camera','')}   🎨 {b.get('palette','')}"
    )


async def _present_briefs(message, ctx: ContextTypes.DEFAULT_TYPE, briefs: list[dict]):
    """Show N briefs, one message per brief, each with Pick/Refine buttons. Final message has Regenerate."""
    if not briefs:
        await message.reply_text("❌ No briefs returned. Send another idea or try /new.")
        return

    ctx.user_data["briefs"] = briefs
    ctx.user_data["stage"] = "picking_brief"

    await message.reply_text(
        f"📝 *{len(briefs)} brief ideas*\n\nPick one, refine it, or regenerate.",
        parse_mode="Markdown",
    )

    for i, b in enumerate(briefs):
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"✅ Pick #{i+1}", callback_data=f"brief_pick_{i}"),
                InlineKeyboardButton(f"✏️ Refine #{i+1}", callback_data=f"brief_refine_{i}"),
            ],
        ])
        await message.reply_text(
            _brief_card(b, i),
            reply_markup=kb,
        )

    nav_kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 Regenerate all", callback_data="brief_regen"),
            InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel"),
        ],
    ])
    await message.reply_text("Next:", reply_markup=nav_kb)


async def _present_single_brief(message, ctx: ContextTypes.DEFAULT_TYPE, brief: dict):
    """Show the selected brief after refinement with Proceed / Refine again buttons."""
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Proceed", callback_data="brief_proceed"),
            InlineKeyboardButton("✏️ Refine more", callback_data="brief_refine_selected"),
        ],
        [InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel")],
    ])
    await message.reply_text(
        "📝 Updated brief\n\n" + _brief_card(brief, 0),
        reply_markup=kb,
    )


# ── Prompt review (preset library path, unchanged) ─────────────────────────

async def _present_prompt(update: Update, ctx: ContextTypes.DEFAULT_TYPE, prompt: str):
    """Show the prompt to the user with action buttons."""
    ctx.user_data["prompt"] = prompt
    ctx.user_data["stage"] = "idle"  # waiting on button click

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Generate video", callback_data="prompt_approve"),
            InlineKeyboardButton("✏️ Make changes", callback_data="prompt_refine"),
        ],
        [InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")],
    ])

    await update.message.reply_text(
        f"🎬 *Video Prompt Ready*\n\n"
        f"{prompt}\n\n"
        f"What's next?\n"
        f"• *Generate video* → I'll send to Higgsfield\n"
        f"• *Make changes* → Tell me what to swap (brand name, character, setting, etc.)",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Handle all button clicks."""
    if not _authorized(update):
        return

    query = update.callback_query

    # Studio pipeline callbacks (answer() called inside)
    if (query.data or "").startswith("studio_"):
        if await studio_on_callback(query, ctx):
            return

    await query.answer()
    action = query.data

    # /story storyboard callbacks
    if action.startswith("story_"):
        parts = action.split("_")
        # format: story_{cmd}_{chat_id}_{scene_idx}  (render has no scene_idx)
        cmd = parts[1]
        chat_id = int(parts[2])

        # callbacks with no scene_idx
        if cmd == "render":
            await _stitch_and_send(query.message, chat_id)
            return

        if cmd == "regen":
            state = _story_state.get(chat_id)
            if not state:
                await query.answer("Session expired. Run /story again.")
                return
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text("🔄 Regenerating storyboard…")
            try:
                brief, scenes = await asyncio.to_thread(topic_to_brief_and_scenes, state["topic"], 40)
            except Exception as e:
                await query.message.reply_text(f"❌ Storyboard regen failed: {str(e)[:300]}")
                return
            state["scenes"] = scenes
            state["brief"] = brief
            await _rerender_storyboard(query.message, chat_id)
            return

        if cmd == "clipapprove":
            scene_idx = int(parts[3])
            state = _story_state.get(chat_id)
            if state:
                clips = state.setdefault("_clip_states", [])
                if scene_idx < len(clips):
                    clips[scene_idx]["approved"] = True
            await query.edit_message_caption(
                caption=f"✅ Clip {scene_idx + 1} approved",
                reply_markup=None,
            )
            await _check_all_clips_done(query.message, chat_id)
            return

        if cmd == "clipskip":
            scene_idx = int(parts[3])
            state = _story_state.get(chat_id)
            if state:
                clips = state.setdefault("_clip_states", [])
                if scene_idx < len(clips):
                    clips[scene_idx]["approved"] = False
            await query.edit_message_caption(
                caption=f"⏭ Clip {scene_idx + 1} skipped",
                reply_markup=None,
            )
            await _check_all_clips_done(query.message, chat_id)
            return

        if cmd == "add":
            state = _story_state.get(chat_id)
            if not state:
                await query.answer("Session expired. Run /story again.")
                return
            new_scene = {
                "title": "New Scene",
                "image_prompt": "Edit this scene prompt",
                "camera_angle": "",
                "motion": "",
                "lighting": "",
                "depth_notes": "",
                "_status": "draft",
            }
            state["scenes"].append(new_scene)
            await query.answer("Scene added.")
            await _rerender_storyboard(query.message, chat_id)
            return

        if cmd == "done":
            state = _story_state.get(chat_id)
            if not state:
                await query.answer("Session expired.")
                return
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text(
                f"🔒 Story locked ({len(state['scenes'])} scenes). "
                "Now generate or review images scene by scene."
            )
            return

        scene_idx = int(parts[3])
        state = _story_state.get(chat_id)
        if not state:
            await query.edit_message_text("⚠️ Storyboard session expired. Run /story again.")
            return
        scenes = state["scenes"]
        scene = scenes[scene_idx] if scene_idx < len(scenes) else None
        if not scene:
            await query.edit_message_text("Scene not found.")
            return

        if cmd == "edit":
            ctx.user_data["stage"] = "awaiting_scene_edit"
            ctx.user_data["scene_edit_idx"] = scene_idx
            ctx.user_data["scene_edit_chat_id"] = chat_id
            scene = scenes[scene_idx]
            current = scene.get("image_prompt", "")
            await query.edit_message_text(
                f"✏️ *Edit Scene {scene_idx + 1}*\n\n"
                f"Current prompt:\n_{current}_\n\n"
                "Send your new prompt text:",
                parse_mode="Markdown",
            )
            return

        if cmd == "deleteimg":
            state["scenes"][scene_idx].pop("_image_path", None)
            state["scenes"][scene_idx]["_status"] = "draft"
            state["scenes"][scene_idx].pop("_telegram_msg_id", None)
            await query.edit_message_caption(
                caption=f"🗑 Scene {scene_idx + 1} image deleted.",
                reply_markup=None,
            )
            return

        if cmd == "delete":
            state["scenes"].pop(scene_idx)
            await query.edit_message_text(f"🗑 Scene {scene_idx + 1} deleted.")
            await _rerender_storyboard(query.message, chat_id)
            return

        if cmd == "skip":
            state["scenes"][scene_idx]["_status"] = "skipped"
            state["scenes"][scene_idx].pop("_image_path", None)
            await query.edit_message_text(f"⏭ Scene {scene_idx + 1} skipped.")
            await _check_all_scenes_done(query.message, chat_id)
            return

        if cmd == "genimg" or cmd == "redo":
            await query.edit_message_text(f"⏳ Generating image for Scene {scene_idx + 1}…")
            enriched = enrich_cinematic_prompt(
                scene.get("image_prompt", ""),
                scene.get("camera_angle", ""),
                scene.get("motion", ""),
                scene.get("lighting", ""),
                scene.get("depth_notes", ""),
            )
            log.info(f"[story genimg] scene={scene_idx + 1} model={DEFAULT_IMAGE_MODEL} prompt={enriched[:80]}")
            try:
                paths = await asyncio.to_thread(
                    lambda: BrowserImageGenerator().generate(enriched, model=DEFAULT_IMAGE_MODEL, count=1)
                )
            except Exception as e:
                err = str(e)
                log.error(f"[story genimg] scene {scene_idx + 1} failed: {err}")
                await query.message.reply_text(
                    f"❌ Image gen failed (scene {scene_idx + 1}):\n`{err[:500]}`",
                    parse_mode="Markdown",
                )
                return
            if not paths:
                await query.message.reply_text(f"❌ No image returned for scene {scene_idx + 1}.")
                return
            img_path = paths[0]
            log.info(f"[story genimg] scene {scene_idx + 1} image saved: {img_path}")
            state["scenes"][scene_idx]["_image_path"] = img_path
            state["scenes"][scene_idx]["_status"] = "image_ready"
            state["scenes"][scene_idx]["_prompt"] = enriched

            total = len(scenes)
            title = scene.get("title") or scene.get("scene_title") or f"Scene {scene_idx + 1}"
            caption = f"Scene {scene_idx + 1}/{total} — {title}"
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Approve", callback_data=f"story_approve_{chat_id}_{scene_idx}"),
                InlineKeyboardButton("🔁 Redo", callback_data=f"story_redo_{chat_id}_{scene_idx}"),
                InlineKeyboardButton("⏭ Skip", callback_data=f"story_skip_{chat_id}_{scene_idx}"),
                InlineKeyboardButton("🗑 Delete", callback_data=f"story_deleteimg_{chat_id}_{scene_idx}"),
            ]])
            log.info(f"[story genimg] sending image to Telegram for scene {scene_idx + 1}")
            with open(img_path, "rb") as f:
                msg = await query.message.reply_photo(photo=f, caption=caption, reply_markup=kb)
            state["scenes"][scene_idx]["_telegram_msg_id"] = msg.message_id
            return

        if cmd == "approve":
            state["scenes"][scene_idx]["_status"] = "approved"
            # store enriched prompt for video gen
            state["scenes"][scene_idx].setdefault("_enriched_prompt", enrich_cinematic_prompt(
                scene.get("image_prompt", ""),
                scene.get("camera_angle", ""),
                scene.get("motion", ""),
                scene.get("lighting", ""),
                scene.get("depth_notes", ""),
            ))
            title = scene.get("title") or f"Scene {scene_idx + 1}"
            await query.edit_message_caption(
                caption=f"✅ Approved — Scene {scene_idx + 1}: {title}",
                reply_markup=None,
            )
            await _check_all_scenes_done(query.message, chat_id)
            return

    # Prompt library — category picked
    if action.startswith("cat_"):
        cat_key = action[4:]
        prompts = get_prompts(cat_key)
        if not prompts:
            await query.edit_message_text("Category not found.")
            return
        ctx.user_data["current_category"] = cat_key

        keyboard = []
        for i, p in enumerate(prompts):
            preview = p[:60] + "..." if len(p) > 60 else p
            keyboard.append([InlineKeyboardButton(f"{i+1}. {preview}", callback_data=f"tpl_{cat_key}_{i}")])
        keyboard.append([InlineKeyboardButton("⬅️ Back", callback_data="cat_back")])

        await query.edit_message_text(
            f"📂 *Pick a template:*",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    if action == "cat_back":
        categories = list_categories()
        keyboard = []
        row = []
        for key, label in categories:
            row.append(InlineKeyboardButton(label, callback_data=f"cat_{key}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        keyboard.append([InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")])
        await query.edit_message_text(
            "📚 *Prompt Library*\n\nPick a category:",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    # Prompt library — template picked
    if action.startswith("tpl_"):
        parts = action[4:].rsplit("_", 1)
        cat_key = parts[0]
        idx = int(parts[1])
        prompt = get_prompt(cat_key, idx)
        if not prompt:
            await query.edit_message_text("Template not found.")
            return
        ctx.user_data["prompt"] = prompt
        ctx.user_data["stage"] = "idle"

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Generate video", callback_data="prompt_approve"),
                InlineKeyboardButton("✏️ Customize", callback_data="prompt_refine"),
            ],
            [InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")],
        ])
        await query.edit_message_text(
            f"🎬 Template Loaded\n\n{prompt}\n\n"
            f"What's next?\n"
            f"• Generate video → Send to Higgsfield\n"
            f"• Customize → Tell me what to swap (brand, character, setting, etc.)",
            reply_markup=keyboard,
        )
        return

    # Brief callbacks
    if action.startswith("brief_pick_"):
        idx = int(action.split("_")[-1])
        briefs = ctx.user_data.get("briefs", [])
        if idx >= len(briefs):
            await query.edit_message_text("Brief not found. Send /new to start.")
            return
        brief = briefs[idx]
        ctx.user_data["selected_brief"] = brief
        ctx.user_data["prompt"] = brief.get("video_prompt", "")
        ctx.user_data["image_prompt"] = brief.get("image_prompt", "")
        ctx.user_data["stage"] = "idle"
        # Reset mode/scenes so stale multiscene state from a previous pick doesn't leak
        ctx.user_data.pop("mode", None)
        ctx.user_data.pop("scenes", None)
        ctx.user_data.pop("scene_images", None)
        await query.edit_message_text(
            f"✅ Picked: *{brief.get('title','')}*",
            parse_mode="Markdown",
        )
        await _ask_mode(query.message, ctx)
        return

    if action.startswith("brief_refine_") and action != "brief_refine_selected":
        idx = int(action.split("_")[-1])
        briefs = ctx.user_data.get("briefs", [])
        if idx >= len(briefs):
            await query.edit_message_text("Brief not found.")
            return
        ctx.user_data["selected_brief"] = briefs[idx]
        ctx.user_data["stage"] = "awaiting_brief_refinement"
        await query.edit_message_text(
            f"✏️ Refining brief #{idx+1}: *{briefs[idx].get('title','')}*\n\n"
            "Tell me what to change. Examples:\n"
            "• \"Make it nighttime with neon signage\"\n"
            "• \"Swap the villa for a penthouse\"\n"
            "• \"More kinetic, less dreamy\"",
            parse_mode="Markdown",
        )
        return

    if action == "brief_refine_selected":
        ctx.user_data["stage"] = "awaiting_brief_refinement"
        await query.edit_message_text(
            "✏️ Tell me what to change on this brief."
        )
        return

    if action == "brief_proceed":
        brief = ctx.user_data.get("selected_brief")
        if not brief:
            await query.edit_message_text("No brief selected. Send /new to start.")
            return
        ctx.user_data["prompt"] = brief.get("video_prompt", "")
        ctx.user_data["image_prompt"] = brief.get("image_prompt", "")
        ctx.user_data.pop("mode", None)
        ctx.user_data.pop("scenes", None)
        ctx.user_data.pop("scene_images", None)
        await _ask_mode(query.message, ctx)
        return

    # Image-stage callbacks
    if action.startswith("imgmodel_"):
        model_key = action[len("imgmodel_"):]
        ctx.user_data["image_model"] = model_key
        mode = ctx.user_data.get("mode")
        log.info("[imgmodel] model selected: %s | mode=%s", model_key, mode)
        if mode == "multiscene":
            log.info("[route] imgmodel → multiscene image gen | scenes=%d", len(ctx.user_data.get("scenes", [])))
            await query.edit_message_text(f"🖼 Image model: *{model_key}*. Generating scene images...", parse_mode="Markdown")
            await _generate_multiscene_images(query.message, ctx)
        else:
            log.info("[route] imgmodel → single clip image count")
            await query.edit_message_text(f"🖼 Model: {model_key} — how many images?")
            await _ask_image_count(query.message, ctx)
        return

    if action.startswith("imgcount_"):
        n = int(action.split("_")[-1])
        ctx.user_data["image_count"] = n
        log.info("[imgcount] count=%d model=%s", n, ctx.user_data.get("image_model"))
        await query.edit_message_text(f"🎨 Generating {n} image(s)...")
        log.info("[imgmodel] calling _generate_images_step with model=%s prompt=%r", ctx.user_data.get("image_model"), (ctx.user_data.get("image_prompt") or ctx.user_data.get("prompt", ""))[:80])
        await _generate_images_step(query.message, ctx)
        return

    if action.startswith("viduration_"):
        raw = action[len("viduration_"):]
        if raw == "custom":
            ctx.user_data["stage"] = "awaiting_video_duration"
            await query.edit_message_text("Type the duration in seconds (e.g. 8, 15, 30):")
            return
        ctx.user_data["video_duration"] = int(raw)
        log.info("[viduration] preset=%s", raw)
        await query.edit_message_text(f"⏱ Duration: {raw}s — how many variants?")
        await _ask_batch_count(query.message, ctx)
        return

    if action == "imgmodel_skip":
        await query.edit_message_text("⏭  Skipping image stage — going straight to video.")
        await _ask_model(query, ctx)
        return

    if action.startswith("img_pick_"):
        idx = int(action.split("_")[-1])
        paths = ctx.user_data.get("image_paths", [])
        if idx >= len(paths):
            await query.edit_message_text("Image not found. Send /new.")
            return
        ctx.user_data["selected_image_path"] = paths[idx]

        # Visuals-first: derive brief FROM this image
        if ctx.user_data.get("mode") == "visuals_first":
            await query.edit_message_text(
                f"✅ Image #{idx+1} picked.\n\n🧠 Deriving brief from frame..."
            )
            try:
                brief = await asyncio.to_thread(
                    brief_from_picked_image,
                    paths[idx],
                    ctx.user_data.get("source_text", ""),
                )
            except Exception as e:
                await query.message.reply_text(f"❌ Brief derive failed: {str(e)[:300]}")
                return
            ctx.user_data["selected_brief"] = brief
            ctx.user_data["prompt"] = brief.get("video_prompt", "")
            await query.message.reply_text(
                "📝 Brief derived from your frame\n\n" + _brief_card(brief, 0),
            )
            await _ask_model(query, ctx)
            return

        await query.edit_message_text(
            f"✅ Image #{idx+1} picked. Picking video model..."
        )
        await _ask_model(query, ctx)
        return

    if action == "img_regen":
        await query.edit_message_text("🔄 Regenerating images...")
        await _generate_images_step(query.message, ctx)
        return

    if action == "img_skip_video":
        await query.edit_message_text("⏭  Skipping image selection — text-to-video path.")
        await _ask_model(query, ctx)
        return

    if action == "brief_regen":
        kind = ctx.user_data.get("source_kind")
        await query.edit_message_text("🔄 Regenerating briefs...")
        try:
            if kind == "text":
                briefs = await asyncio.to_thread(briefs_from_text, ctx.user_data.get("source_text",""), 4)
            elif kind == "image":
                briefs = await asyncio.to_thread(
                    briefs_from_image,
                    ctx.user_data.get("source_image_bytes", b""),
                    "image/jpeg",
                    ctx.user_data.get("source_note",""),
                    4,
                )
            elif kind == "link":
                briefs = await asyncio.to_thread(
                    briefs_from_link,
                    ctx.user_data.get("source_url",""),
                    ctx.user_data.get("source_note",""),
                    4,
                )
            else:
                await query.message.reply_text("Source missing — send /new and start over.")
                return
        except Exception as e:
            await query.message.reply_text(f"❌ Brief regen failed: {e}")
            return
        await _present_briefs(query.message, ctx, briefs)
        return

    if action == "brief_cancel":
        ctx.user_data.clear()
        ctx.user_data["stage"] = "idle"
        await query.edit_message_text("⛔ Cancelled. Send something new whenever.")
        return

    # Prompt review buttons
    if action == "prompt_cancel":
        ctx.user_data.clear()
        ctx.user_data["stage"] = "idle"
        await query.edit_message_text("⛔ Cancelled. Send me something new whenever.")
        return

    if action == "prompt_refine":
        ctx.user_data["stage"] = "awaiting_refinement"
        await query.edit_message_text(
            f"✏️ Make changes\n\n"
            f"Current prompt:\n{ctx.user_data.get('prompt', '')}\n\n"
            f"Tell me what to change. Examples:\n"
            f'• "Replace the car with a Tesla Model S"\n'
            f'• "Change the brand to Nike"\n'
            f'• "Make it daytime instead of night"\n'
            f'• "Add a person in a red jacket"',
        )
        return

    if action == "prompt_approve":
        # Instead of generating immediately, ask which model to use.
        await _ask_model(query, ctx)
        return

    if action.startswith("model_"):
        model_key = action[len("model_"):]
        ctx.user_data["model_key"] = model_key
        label = dict(model_choices()).get(model_key, model_key)
        await query.edit_message_text(
            f"🎛 Model: *{label}*",
            parse_mode="Markdown",
        )
        if ctx.user_data.get("mode") == "multiscene" or ctx.user_data.get("stage") == "awaiting_video_model":
            ctx.user_data["stage"] = "generating_videos"
            log.info("[route] model_ → multiscene video gen with per-scene images")
            await _generate_multiscene_videos(query.message, ctx)
        else:
            log.info("[route] model_ → single video duration ask")
            await _ask_video_duration(query.message, ctx)
        return

    if action.startswith("batch_"):
        n = int(action.split("_")[-1])
        ctx.user_data["batch_count"] = n
        await query.edit_message_text(f"🎬 Generating {n} video(s)...")
        for i in range(n):
            await _generate_video_step(query.message, ctx, variant=i+1, total=n)
        return

    # Video review buttons
    if action == "video_regenerate":
        await query.edit_message_text("🔄 Regenerating with the same prompt...")
        await _generate_video_step(query.message, ctx)
        return

    if action == "video_change":
        ctx.user_data["stage"] = "awaiting_refinement"
        await query.edit_message_text(
            "✏️ Tell me what to change in the prompt, then I'll regenerate.\n\n"
            f"Current prompt:\n{ctx.user_data.get('prompt', '')}"
        )
        return

    if action == "video_approve":
        await query.edit_message_text("✅ Video approved! Where should I post?")
        await _ask_platforms(query.message, ctx)
        return

    if action == "video_cancel":
        ctx.user_data.clear()
        ctx.user_data["stage"] = "idle"
        await query.edit_message_text("⛔ Cancelled. Video saved locally.")
        return

    # Mode picker
    if action == "mode_single":
        ctx.user_data["mode"] = "single"
        ctx.user_data.pop("scenes", None)
        ctx.user_data.pop("scene_images", None)
        log.info("[route] single video path chosen")
        await query.edit_message_text("🎬 Single clip. Pick image model:")
        await _ask_image_model(query.message, ctx)
        return

    if action.startswith("mode_scene_"):
        duration = int(action.split("_")[-1])
        ctx.user_data["scene_duration"] = duration
        ctx.user_data["mode"] = "multiscene"
        log.info("[route] multiscene path chosen duration=%d", duration)
        brief = ctx.user_data.get("selected_brief", {})
        n = max(2, duration // 10)
        await query.edit_message_text(f"🎞 Decomposing into {n} cinematic scenes ({duration}s)...")
        try:
            scenes = await asyncio.to_thread(decompose_to_scenes, brief, duration)
        except Exception as e:
            await query.message.reply_text(f"❌ Scene decomposition failed: {e}")
            return
        ctx.user_data["scenes"] = scenes
        await _show_scene_plan(query.message, ctx, scenes)
        return

    # Multi-scene image approval (new canonical callbacks)
    if action == "approve_images":
        ctx.user_data["stage"] = "awaiting_video_model"
        await query.answer("Images approved!")
        await query.message.reply_text(
            "✅ *Images approved!*\n\nPick a video model to begin generation:",
            parse_mode="Markdown",
        )
        await _ask_model_message(query.message, ctx)
        return

    if action == "change_image_model":
        await query.answer()
        await _ask_image_model(query.message, ctx)
        return

    if action == "approve_video":
        ctx.user_data["stage"] = "awaiting_final_approve"
        await query.answer("Videos approved!")
        await query.message.reply_text(
            "✅ *Videos approved!*\n\nTap *FINAL_APPROVE* to post all, or cancel.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🚀 FINAL_APPROVE → Post", callback_data="final_share"),
                InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel"),
            ]]),
        )
        return

    if action == "final_share":
        approved = [p for p in ctx.user_data.get("scene_video_paths", []) if p]
        if not approved:
            await query.edit_message_text("⚠️ No approved videos found. Generate again.")
            return
        ctx.user_data["video_path"] = approved[0]
        ctx.user_data["video_url"] = (ctx.user_data.get("scene_video_urls") or [None])[0]
        ctx.user_data["stage"] = "completed"
        await query.edit_message_text("🚀 Final approved! Where should I post?")
        await _ask_platforms(query.message, ctx)
        return

    if action == "change_video_model":
        await query.answer()
        await query.message.reply_text("🔄 Pick a new video model:")
        await _ask_model_message(query.message, ctx)
        return

    if action.startswith("regenerate_video_scene_"):
        idx = int(action.split("_")[-1]) - 1
        scenes = ctx.user_data.get("scenes", [])
        scene_images = ctx.user_data.get("scene_images", [])
        if idx >= len(scenes):
            await query.answer("Scene not found.")
            return
        model_key = ctx.user_data.get("model_key", DEFAULT_MODEL_KEY)
        model_slug = resolve_model(model_key)
        scene = scenes[idx]
        img_path = scene_images[idx] if idx < len(scene_images) else None
        video_prompt = scene.get("video_prompt") or scene.get("image_prompt", "")
        await query.answer()
        await query.message.reply_text(f"🔄 Regenerating video scene {idx + 1}...")
        try:
            if img_path and os.path.exists(img_path):
                image_url = await asyncio.to_thread(_upload_image, img_path)
                video_url = await asyncio.to_thread(generate_video, video_prompt, image_url, model_slug, None, None)
            else:
                video_url = await asyncio.to_thread(generate_video, video_prompt, None, model_slug, None, None)
        except Exception as e:
            await query.message.reply_text(f"❌ Regen failed: {str(e)[:200]}")
            return
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        vpath = os.path.join(VIDEOS_DIR, f"scene_{idx + 1}_regen_{timestamp}.mp4")
        await asyncio.to_thread(download_video, video_url, vpath)
        video_paths = ctx.user_data.get("scene_video_paths", [])
        while len(video_paths) <= idx:
            video_paths.append(None)
        video_paths[idx] = vpath
        ctx.user_data["scene_video_paths"] = video_paths
        with open(vpath, "rb") as f:
            await query.message.reply_video(video=f, caption=f"🔄 Scene {idx + 1} regenerated")
        await _show_scene_videos(query.message, ctx, video_paths, model_slug=model_slug)
        return

    # Legacy alias kept for backward compat
    if action == "scene_approve_images":
        ctx.user_data["stage"] = "awaiting_video_model"
        await query.answer("Images approved!")
        await query.message.reply_text("✅ Images approved! Pick video model:")
        await _ask_model_message(query.message, ctx)
        return

    if action.startswith("regenerate_scene_"):
        # canonical: regenerate_scene_01, regenerate_scene_02 etc
        idx = int(action.split("_")[-1]) - 1
        scenes = ctx.user_data.get("scenes", [])
        model = ctx.user_data.get("image_model", DEFAULT_IMAGE_MODEL)
        if idx >= len(scenes):
            await query.answer("Scene not found.")
            return
        scene = scenes[idx]
        enriched = enrich_cinematic_prompt(
            scene.get("image_prompt", ""),
            scene.get("camera_angle", ""),
            scene.get("motion", ""),
            scene.get("lighting", ""),
            scene.get("depth_notes", ""),
        )
        await query.answer()
        await query.message.reply_text(f"🔄 Regenerating scene {idx + 1}...")
        ok, info = credits_mod.charge(model, kind="image")
        if not ok:
            await query.message.reply_text("⛔ Credit cap reached.")
            return
        try:
            def _redo(p=enriched, m=model):
                g = BrowserImageGenerator()
                return g.generate(p, model=m, count=1)
            paths = await asyncio.to_thread(_redo)
            new_path = paths[0] if paths else None
        except Exception as e:
            credits_mod.refund(model, kind="image")
            await query.message.reply_text(f"❌ Redo failed: {str(e)[:200]}")
            return
        scene_images = ctx.user_data.get("scene_images", [])
        while len(scene_images) <= idx:
            scene_images.append(None)
        scene_images[idx] = new_path
        ctx.user_data["scene_images"] = scene_images
        if new_path and os.path.exists(new_path):
            with open(new_path, "rb") as f:
                await query.message.reply_photo(photo=f, caption=f"Scene {idx + 1} (redone)")
        await _show_scene_images(query.message, ctx, scene_images)
        return

    if action.startswith("scene_redo_"):
        idx = int(action.split("_")[-1])
        scenes = ctx.user_data.get("scenes", [])
        model = ctx.user_data.get("image_model", DEFAULT_IMAGE_MODEL)
        if idx >= len(scenes):
            await query.edit_message_text("Scene not found.")
            return
        scene = scenes[idx]
        enriched = enrich_cinematic_prompt(
            scene.get("image_prompt", ""),
            scene.get("camera_angle", ""),
            scene.get("motion", ""),
            scene.get("lighting", ""),
            scene.get("depth_notes", ""),
        )
        await query.edit_message_text(f"🔄 Regenerating scene {idx + 1}...")
        ok, info = credits_mod.charge(model, kind="image")
        if not ok:
            await query.message.reply_text("⛔ Credit cap reached.")
            return
        try:
            def _redo(p=enriched, m=model):
                g = BrowserImageGenerator()
                return g.generate(p, model=m, count=1)
            paths = await asyncio.to_thread(_redo)
            new_path = paths[0] if paths else None
        except Exception as e:
            credits_mod.refund(model, kind="image")
            await query.message.reply_text(f"❌ Redo failed: {str(e)[:200]}")
            return
        scene_images = ctx.user_data.get("scene_images", [])
        while len(scene_images) <= idx:
            scene_images.append(None)
        scene_images[idx] = new_path
        ctx.user_data["scene_images"] = scene_images
        if new_path and os.path.exists(new_path):
            with open(new_path, "rb") as f:
                await query.message.reply_photo(photo=f, caption=f"Scene {idx + 1} (redone)")
        await _show_scene_images(query.message, ctx, scene_images)
        return

    # Multi-scene video approval
    if action == "scene_approve_videos":
        approved = [p for p in ctx.user_data.get("scene_video_paths", []) if p]
        if not approved:
            await query.edit_message_text("⚠️ No approved videos. Generate again with /new.")
            return
        ctx.user_data["video_path"] = approved[0]
        ctx.user_data["video_url"] = (ctx.user_data.get("scene_video_urls") or [None])[0]
        await query.edit_message_text("✅ Videos approved! Where should I post?")
        await _ask_platforms(query.message, ctx)
        return

    if action.startswith("scene_skip_"):
        idx = int(action.split("_")[-1])
        video_paths = ctx.user_data.get("scene_video_paths", [])
        if idx < len(video_paths):
            video_paths[idx] = None
            ctx.user_data["scene_video_paths"] = video_paths
        await query.answer(f"Scene {idx + 1} skipped.")
        return

    # Platform selection
    if action.startswith("plat_"):
        await _handle_platform_choice(query, ctx, action)
        return

    # Final confirmation
    if action == "confirm_yes":
        await _post_to_platforms(query, ctx)
        return

    if action == "confirm_no":
        ctx.user_data.clear()
        ctx.user_data["stage"] = "idle"
        await query.edit_message_text("⛔ Posting cancelled. Video is saved locally.")
        return


# ── Image stage ─────────────────────────────────────────────────────────────

async def _ask_image_model(message, ctx: ContextTypes.DEFAULT_TYPE):
    """Show image-model picker. User may also skip directly to video."""
    choices = list_image_models()
    keyboard = []
    row = []
    for key, label in choices:
        row.append(InlineKeyboardButton(label, callback_data=f"imgmodel_{key}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([
        InlineKeyboardButton("⏭  Skip → video", callback_data="imgmodel_skip"),
        InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel"),
    ])
    await message.reply_text(
        "🖼 *Pick an image model*\n\n"
        "I'll generate 4 images first. You pick one → it becomes the reference for the video.\n\n"
        "Or *Skip → video* to go straight to text-to-video.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def _ask_image_count(message, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("1", callback_data="imgcount_1"),
        InlineKeyboardButton("2", callback_data="imgcount_2"),
        InlineKeyboardButton("4", callback_data="imgcount_4"),
    ]])
    await message.reply_text("How many images?", reply_markup=kb)


async def _generate_images_step(message, ctx: ContextTypes.DEFAULT_TYPE):
    """Generate N images via Higgsfield browser, show as media group with pick buttons."""
    model = ctx.user_data.get("image_model", DEFAULT_IMAGE_MODEL)
    prompt = ctx.user_data.get("image_prompt") or ctx.user_data.get("prompt", "")
    log.info("[gen_images] entered: model=%s prompt=%r", model, prompt[:80] if prompt else "")
    if not prompt:
        await message.reply_text("No image prompt. Send /new.")
        return

    # Credit check
    ok, info = credits_mod.charge(model, kind="image")
    if not ok:
        await message.reply_text(
            f"⛔ Credit cap reached. Used {info['used']}/{info['cap']}. "
            f"This would cost {info['attempted_cost']}. Try /credits or wait for monthly reset."
        )
        return

    count = ctx.user_data.get("image_count", 4)
    await message.reply_text(
        f"🎨 Generating {count} image(s) with {model}\n"
        f"(this may take 30-90s — Higgsfield browser automation)",
    )

    try:
        log.info("[gen_images] launching BrowserImageGenerator model=%s count=%d", model, count)
        def _gen():
            g = BrowserImageGenerator()
            return g.generate(prompt, model=model, count=count)
        paths = await asyncio.to_thread(_gen)
        log.info("[gen_images] got %d path(s)", len(paths) if paths else 0)
    except Exception as e:
        log.exception("[gen_images] EXCEPTION during image generation model=%s", model)
        credits_mod.refund(model, kind="image")
        await message.reply_text(
            f"❌ Image gen failed: {str(e)[:300]}\n\n"
            "Common causes:\n"
            "• Session expired — run `python higgsfield_image.py --login` to re-login\n"
            "• Selectors stale — check `screenshots/` for latest captures"
        )
        return

    if not paths:
        credits_mod.refund(model, kind="image")
        await message.reply_text("❌ No images returned. Check screenshots/ and calibrate selectors.")
        return

    ctx.user_data["image_paths"] = paths

    # Send as media group
    from telegram import InputMediaPhoto
    try:
        media = []
        for i, p in enumerate(paths[:10]):
            with open(p, "rb") as f:
                media.append(InputMediaPhoto(media=f.read(), caption=f"#{i+1}" if i == 0 else None))
        await message.reply_media_group(media=media)
    except Exception as e:
        log.error(f"media group failed: {e}")
        for p in paths:
            try:
                with open(p, "rb") as f:
                    await message.reply_photo(photo=f)
            except Exception:
                continue

    # Pick buttons
    kb_rows = []
    row = []
    for i in range(len(paths)):
        row.append(InlineKeyboardButton(f"✅ #{i+1}", callback_data=f"img_pick_{i}"))
        if len(row) == 4:
            kb_rows.append(row)
            row = []
    if row:
        kb_rows.append(row)
    kb_rows.append([
        InlineKeyboardButton("🔄 Regenerate", callback_data="img_regen"),
        InlineKeyboardButton("⏭  Text→video", callback_data="img_skip_video"),
    ])
    kb_rows.append([InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel")])
    await message.reply_text(
        "🖼 Pick the image you want to animate (or regen / skip to text-to-video):",
        reply_markup=InlineKeyboardMarkup(kb_rows),
    )


# ── Model picker ────────────────────────────────────────────────────────────

async def _ask_model(query, ctx: ContextTypes.DEFAULT_TYPE):
    """Show model selector via query.edit_message_text (for inline callback use)."""
    choices = model_choices()
    keyboard = []
    row = []
    for key, label in choices:
        row.append(InlineKeyboardButton(label, callback_data=f"model_{key}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")])

    await query.edit_message_text(
        "🎛 *Pick a video model:*\n\n"
        "Different models = different look, speed & cost.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def _ask_model_message(message, ctx: ContextTypes.DEFAULT_TYPE):
    """Show video model selector as a new message (for use after image approval)."""
    choices = model_choices()
    keyboard = []
    row = []
    for key, label in choices:
        row.append(InlineKeyboardButton(label, callback_data=f"model_{key}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("⛔ Cancel", callback_data="prompt_cancel")])

    await message.reply_text(
        "🎛 *Pick a video model:*\n\n"
        "Approved images will be used as keyframes for each scene.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


# ── Batch picker ────────────────────────────────────────────────────────────

async def _ask_video_duration(message, ctx: ContextTypes.DEFAULT_TYPE):
    from higgsfield_client import DURATION_ALLOWED
    model_slug = resolve_model(ctx.user_data.get("model_key", DEFAULT_MODEL_KEY))
    allowed = DURATION_ALLOWED.get(model_slug)
    if allowed:
        btns = [InlineKeyboardButton(f"{d}s", callback_data=f"viduration_{d}") for d in allowed]
        btns.append(InlineKeyboardButton("Custom", callback_data="viduration_custom"))
        hint = f"_{model_slug} allows: {', '.join(str(d) + 's' for d in allowed)}_"
    else:
        btns = [
            InlineKeyboardButton("5s",  callback_data="viduration_5"),
            InlineKeyboardButton("10s", callback_data="viduration_10"),
            InlineKeyboardButton("15s", callback_data="viduration_15"),
            InlineKeyboardButton("30s", callback_data="viduration_30"),
            InlineKeyboardButton("Custom", callback_data="viduration_custom"),
        ]
        hint = f"_{model_slug}: any duration_"
    log.info("[duration] asking duration for model=%s allowed=%s", model_slug, allowed)
    await message.reply_text(
        f"⏱ *Video duration?*\n\n{hint}",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([btns]),
    )


async def _ask_batch_count(message, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1×", callback_data="batch_1"),
            InlineKeyboardButton("2×", callback_data="batch_2"),
            InlineKeyboardButton("4×", callback_data="batch_4"),
            InlineKeyboardButton("8×", callback_data="batch_8"),
        ],
        [InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel")],
    ])
    model_slug = resolve_model(ctx.user_data.get("model_key", DEFAULT_MODEL_KEY))
    est = credits_mod.cost_for(model_slug)
    s = credits_mod.status()
    await message.reply_text(
        f"🔢 *How many variants?*\n\n"
        f"Est. cost per video: {est} credits\n"
        f"Remaining this month: {s['remaining']}",
        parse_mode="Markdown",
        reply_markup=kb,
    )


# ── Video generation ────────────────────────────────────────────────────────

async def _generate_video_step(message, ctx: ContextTypes.DEFAULT_TYPE, variant: int = 1, total: int = 1):
    """Send prompt to Higgsfield, download video, send to Telegram for review."""
    if ctx.user_data.get("mode") == "multiscene":
        log.error("[guardrail] _generate_video_step called in multiscene mode — aborting")
        await message.reply_text("❌ Internal routing error: single-clip video gen called in multiscene mode. Send /new.")
        return
    log.info("[route] single video path | variant=%d/%d", variant, total)
    prompt = ctx.user_data.get("prompt", "")
    if not prompt:
        await message.reply_text("No prompt found. Send /new to start over.")
        return

    model_key = ctx.user_data.get("model_key", DEFAULT_MODEL_KEY)
    model_slug = resolve_model(model_key)
    use_browser = os.getenv("HIGGSFIELD_MODE", "browser").lower() == "browser"
    ref_image = ctx.user_data.get("selected_image_path")
    if ref_image and use_browser:
        # Browser path has no image support; route to API for true image-to-video
        use_browser = False

    # Credit check + charge
    ok, info = credits_mod.charge(model_slug, kind="video")
    if not ok:
        await message.reply_text(
            f"⛔ Credit cap hit. Used {info['used']}/{info['cap']}. "
            f"Video costs {info['attempted_cost']}. Wait for monthly reset."
        )
        return

    tag = f"[{variant}/{total}] " if total > 1 else ""
    await message.reply_text(
        f"🎬 {tag}Higgsfield generating...\n"
        f"Mode: {'🌐 Browser' if use_browser else '⚡ API'} | Model: {model_slug}"
        + (f"\n🖼 Image ref: {os.path.basename(ref_image)}" if ref_image else "")
    )

    video_path = None
    video_url = None

    if use_browser:
        try:
            def _browser_gen():
                gen = BrowserVideoGenerator()
                return gen.generate(prompt, model=model_slug)
            video_path = await asyncio.to_thread(_browser_gen)
        except Exception as e:
            log.exception("Browser gen failed")
            await message.reply_text(
                f"🌐 Browser gen failed: {str(e)[:300]}\n⚡ Falling back to API..."
            )
            use_browser = False

    if not use_browser:
        try:
            api_image_url = None
            if ref_image and os.path.exists(ref_image):
                api_image_url = await asyncio.to_thread(_upload_image, ref_image)
            video_duration = ctx.user_data.get("video_duration")
            _fallback = "dop-turbo" if model_slug != "dop-turbo" else "dop"
            video_url = await asyncio.to_thread(generate_video, prompt, api_image_url, model_slug, video_duration, _fallback)
        except Exception as e:
            credits_mod.refund(model_slug, kind="video")
            await message.reply_text(
                f"❌ Higgsfield error: {str(e)[:300]}\n\nSend /new to retry."
            )
            return

        ctx.user_data["video_url"] = video_url
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        video_path = os.path.join(VIDEOS_DIR, f"video_{timestamp}_{variant}.mp4")
        try:
            await asyncio.to_thread(download_video, video_url, video_path)
        except Exception as e:
            credits_mod.refund(model_slug, kind="video")
            await message.reply_text(f"❌ Download error: {e}")
            return

    ctx.user_data["video_path"] = video_path
    ctx.user_data["stage"] = "video_ready"

    await message.reply_text("📤 Sending video for your review...")
    try:
        with open(video_path, "rb") as vf:
            await message.reply_video(
                video=vf,
                caption="🎬 Here's your video! What do you think?",
            )
    except Exception:
        await message.reply_text(
            f"⚠️ Couldn't attach in chat (file too large).\n"
            f"Saved at: `{video_path}`\n"
            f"URL: {video_url}",
            parse_mode="Markdown",
        )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Looks good!", callback_data="video_approve"),
            InlineKeyboardButton("🔄 Regenerate", callback_data="video_regenerate"),
        ],
        [
            InlineKeyboardButton("✏️ Change prompt", callback_data="video_change"),
            InlineKeyboardButton("⛔ Cancel", callback_data="video_cancel"),
        ],
    ])

    await message.reply_text("How does it look?", reply_markup=keyboard)


# ── Platform selection & posting ────────────────────────────────────────────

async def _ask_platforms(message, ctx: ContextTypes.DEFAULT_TYPE):
    li = bool(os.getenv("LINKEDIN_ACCESS_TOKEN"))
    ig = bool(os.getenv("INSTAGRAM_ACCESS_TOKEN"))

    if not li and not ig:
        await message.reply_text(
            "⚠️ No platforms configured.\n"
            f"Video saved at: `{ctx.user_data.get('video_path', '')}`",
            parse_mode="Markdown",
        )
        return

    buttons = []
    row = []
    if li:
        row.append(InlineKeyboardButton("💼 LinkedIn", callback_data="plat_linkedin"))
    if ig:
        row.append(InlineKeyboardButton("📸 Instagram", callback_data="plat_instagram"))
    buttons.append(row)

    if li and ig:
        buttons.append([InlineKeyboardButton("🚀 Post to BOTH", callback_data="plat_all")])

    buttons.append([InlineKeyboardButton("⛔ Don't post", callback_data="plat_none")])

    ctx.user_data["stage"] = "picking_platforms"
    await message.reply_text(
        "📱 *Where should I post?*",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def _handle_platform_choice(query, ctx: ContextTypes.DEFAULT_TYPE, action: str):
    if action == "plat_none":
        ctx.user_data.clear()
        ctx.user_data["stage"] = "idle"
        await query.edit_message_text("👍 Video saved but not posted.")
        return

    platforms = []
    if action == "plat_all":
        if os.getenv("LINKEDIN_ACCESS_TOKEN"):
            platforms.append("linkedin")
        if os.getenv("INSTAGRAM_ACCESS_TOKEN"):
            platforms.append("instagram")
    elif action == "plat_linkedin":
        platforms = ["linkedin"]
    elif action == "plat_instagram":
        platforms = ["instagram"]

    ctx.user_data["selected_platforms"] = platforms

    pretty = ", ".join(p.title() for p in platforms)
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"✅ Post to {pretty}", callback_data="confirm_yes"),
            InlineKeyboardButton("⛔ Cancel", callback_data="confirm_no"),
        ],
    ])
    await query.edit_message_text(
        f"🚀 Ready to post to *{pretty}*. Confirm?",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


def _upload_video_file(local_path: str) -> str:
    """Upload a local MP4 to Higgsfield assets and return a public URL."""
    from higgsfield_client import _headers, BASE_URL
    import requests as _req
    try:
        with open(local_path, "rb") as f:
            resp = _req.post(
                f"{BASE_URL}/v1/assets",
                headers={k: v for k, v in _headers().items() if k != "Content-Type"},
                files={"file": (os.path.basename(local_path), f, "video/mp4")},
                timeout=120,
            )
        if resp.status_code in (200, 201):
            data = resp.json()
            url = data.get("url") or data.get("asset_url") or data.get("video_url")
            if url:
                return url
        raise RuntimeError(f"Asset upload {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        raise RuntimeError(f"Video upload failed: {e}") from e


async def _post_to_platforms(query, ctx: ContextTypes.DEFAULT_TYPE):
    platforms = ctx.user_data.get("selected_platforms", [])
    video_path = ctx.user_data.get("video_path", "")
    video_url = ctx.user_data.get("video_url", "")
    prompt = ctx.user_data.get("prompt", "")

    await query.edit_message_text(f"📤 Posting to {', '.join(platforms)}...")

    results = []
    for platform in platforms:
        try:
            await query.message.reply_text(f"📤 Uploading to {platform.title()}...")
            caption = await asyncio.to_thread(generate_caption, prompt, platform.title())

            if platform == "linkedin":
                post_urn = await asyncio.to_thread(post_video, video_path, caption)
                results.append(f"✅ *LinkedIn:* Posted ({post_urn})")
            elif platform == "instagram":
                ig_url = video_url
                if not ig_url and video_path and os.path.exists(video_path):
                    await query.message.reply_text("☁️ Uploading local video for Instagram...")
                    ig_url = await asyncio.to_thread(_upload_video_file, video_path)
                media_id = await asyncio.to_thread(post_reel, ig_url, caption)
                results.append(f"✅ *Instagram:* Reel published (ID: {media_id})")
        except Exception as e:
            results.append(f"❌ *{platform.title()}:* {str(e)[:200]}")
            log.error(f"{platform} error: {e}")

    summary = "📊 *Post Summary*\n\n" + "\n".join(results)
    await query.message.reply_text(summary, parse_mode="Markdown")

    ctx.user_data.clear()
    ctx.user_data["stage"] = "idle"


# ── /story storyboard state ─────────────────────────────────────────────────
# Stored in module-level dict (in-memory, keyed by chat_id):
#   _story_state[chat_id] = {
#       "brief": dict,
#       "scenes": list[dict],
#       "topic": str,
#   }
_story_state: dict[int, dict] = {}


async def cmd_story(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update):
        return
    topic = " ".join(ctx.args).strip() if ctx.args else ""
    if not topic:
        await update.message.reply_text(
            "Usage: `/story <topic>`\nExample: `/story a lone astronaut on Mars at sunrise`",
            parse_mode="Markdown",
        )
        return

    chat_id = update.effective_chat.id
    await update.message.reply_text(f"🎬 Building storyboard for: _{topic}_\n_(this takes ~10–20s)_", parse_mode="Markdown")

    try:
        brief, scenes = await asyncio.to_thread(topic_to_brief_and_scenes, topic, 40)
    except Exception as e:
        await update.message.reply_text(f"❌ Storyboard generation failed: {str(e)[:300]}")
        return

    _story_state[chat_id] = {"brief": brief, "scenes": scenes, "topic": topic}

    header = (
        f"📋 *Storyboard for:* {topic}\n\n"
        f"*{brief.get('title', '')}*\n"
        f"_{brief.get('hook', '')}_\n\n"
        f"{len(scenes)} scenes planned."
    )
    header_kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("➕ Add Scene", callback_data=f"story_add_{chat_id}"),
        InlineKeyboardButton("🔄 Regen Storyboard", callback_data=f"story_regen_{chat_id}"),
        InlineKeyboardButton("✅ Done Editing", callback_data=f"story_done_{chat_id}"),
    ]])
    await update.message.reply_text(header, parse_mode="Markdown", reply_markup=header_kb)

    for i, scene in enumerate(scenes):
        await _send_scene_card(update.message, chat_id, i, scene, len(scenes))


async def _send_scene_card(message, chat_id: int, i: int, scene: dict, total: int):
    # derive a short title
    title = scene.get("title") or scene.get("scene_title") or f"Scene {i + 1}"
    # short description: prefer explicit description, fall back to truncated image_prompt
    desc_raw = scene.get("description") or scene.get("image_prompt") or ""
    desc = desc_raw[:120].rstrip() + ("…" if len(desc_raw) > 120 else "")

    text = (
        f"Scene {i + 1}/{total} — {title}\n"
        f"📷 {scene.get('camera_angle', '')}\n"
        f"💡 {scene.get('lighting', '')}\n\n"
        f"{desc}"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🖼 Gen Image", callback_data=f"story_genimg_{chat_id}_{i}"),
        InlineKeyboardButton("✏️ Edit", callback_data=f"story_edit_{chat_id}_{i}"),
        InlineKeyboardButton("🗑 Delete", callback_data=f"story_delete_{chat_id}_{i}"),
        InlineKeyboardButton("⏭ Skip", callback_data=f"story_skip_{chat_id}_{i}"),
    ]])
    await message.reply_text(text, reply_markup=kb)


async def _rerender_storyboard(message, chat_id: int):
    """Send fresh scene cards after add/delete so numbering stays correct."""
    state = _story_state.get(chat_id)
    if not state:
        return
    scenes = state["scenes"]
    total = len(scenes)
    if total == 0:
        await message.reply_text("No scenes left. Add one or run /story again.")
        return
    await message.reply_text(f"📋 Storyboard updated — {total} scene(s):")
    for i, scene in enumerate(scenes):
        await _send_scene_card(message, chat_id, i, scene, total)


# ── Story video generation helpers ──────────────────────────────────────────

def _all_resolved(scenes: list) -> bool:
    return all(s.get("_status") in ("approved", "skipped") for s in scenes)


async def _check_all_scenes_done(message, chat_id: int):
    state = _story_state.get(chat_id)
    if not state:
        return
    scenes = state["scenes"]
    if not _all_resolved(scenes):
        return

    approved = [s for s in scenes if s.get("_status") == "approved"]
    if not approved:
        await message.reply_text("All scenes skipped — nothing to generate.")
        return

    await message.reply_text(
        f"✅ All scenes reviewed. Starting video generation for {len(approved)} scene(s)…"
    )

    clip_states = []
    for i, scene in enumerate(scenes):
        if scene.get("_status") != "approved":
            continue
        img_path = scene.get("_image_path")
        prompt = scene.get("_enriched_prompt") or scene.get("image_prompt", "")
        scene_num = scenes.index(scene) + 1
        await message.reply_text(f"⏳ Generating video for Scene {scene_num}…")
        log.info(f"[story video] generating scene {scene_num} prompt={prompt[:60]}")
        try:
            video_url = await asyncio.to_thread(_gen_video_for_scene, prompt, img_path)
        except Exception as e:
            err = str(e)
            log.error(f"[story video] scene {scene_num} failed: {err}")
            await message.reply_text(f"❌ Scene {scene_num} video failed:\n`{err[:400]}`", parse_mode="Markdown")
            clip_states.append({"path": None, "approved": False})
            continue

        vpath = os.path.join(VIDEOS_DIR, f"story_{chat_id}_scene{scene_num}.mp4")
        await asyncio.to_thread(download_video, video_url, vpath)
        scene["_video_path"] = vpath
        clip_idx = len(clip_states)
        clip_states.append({"path": vpath, "approved": None})

        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Approve", callback_data=f"story_clipapprove_{chat_id}_{clip_idx}"),
            InlineKeyboardButton("⏭ Skip", callback_data=f"story_clipskip_{chat_id}_{clip_idx}"),
        ]])
        log.info(f"[story video] sending clip {clip_idx + 1} to Telegram")
        with open(vpath, "rb") as f:
            await message.reply_video(video=f, caption=f"🎬 Clip {clip_idx + 1} — Scene {scene_num}", reply_markup=kb)

    if not clip_states:
        await message.reply_text("No videos generated.")
        return

    state["_clip_states"] = clip_states
    await message.reply_text(
        f"⏳ {len(clip_states)} clip(s) sent. Approve or skip each one above."
    )


async def _check_all_clips_done(message, chat_id: int):
    state = _story_state.get(chat_id)
    if not state:
        return
    clips = state.get("_clip_states", [])
    if any(c["approved"] is None for c in clips):
        return  # still pending
    approved_paths = [c["path"] for c in clips if c["approved"] and c["path"]]
    if not approved_paths:
        await message.reply_text("All clips skipped — nothing to stitch.")
        return
    state["_video_paths"] = approved_paths
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🎬 Render Final Video", callback_data=f"story_render_{chat_id}_0"),
    ]])
    await message.reply_text(
        f"✅ {len(approved_paths)} clip(s) approved. Stitch into final video?",
        reply_markup=kb,
    )


def _gen_video_for_scene(prompt: str, img_path: str) -> str:
    """Blocking: upload image → submit video → poll → return URL."""
    image_url = _upload_image(img_path)
    from video_generator import VIDEO_MODEL
    generation_id, maybe_url = _submit_video(image_url, prompt, VIDEO_MODEL)
    if not generation_id:
        return maybe_url
    return _poll_video(generation_id, maybe_url)


async def _stitch_and_send(message, chat_id: int):
    state = _story_state.get(chat_id)
    if not state:
        return
    paths = state.get("_video_paths", [])
    if len(paths) < 2:
        if paths:
            await message.reply_text("Only one clip — no stitching needed.")
        else:
            await message.reply_text("No clips to stitch.")
        return

    await message.reply_text("⏳ Stitching clips…")
    list_file = os.path.join(VIDEOS_DIR, f"story_{chat_id}_list.txt")
    out_path = os.path.join(VIDEOS_DIR, f"story_{chat_id}_final.mp4")
    with open(list_file, "w") as f:
        for p in paths:
            f.write(f"file '{p}'\n")

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
        "-c", "copy", out_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        await message.reply_text(f"❌ ffmpeg failed:\n{stderr.decode()[-300:]}")
        return

    with open(out_path, "rb") as f:
        await message.reply_video(video=f, caption="🎬 Final stitched video")


# ── Multi-scene helpers ─────────────────────────────────────────────────────

async def _ask_mode(message, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🎬 Single clip", callback_data="mode_single")],
        [
            InlineKeyboardButton("🎞 20s (2 scenes)", callback_data="mode_scene_20"),
            InlineKeyboardButton("🎞 40s (4 scenes)", callback_data="mode_scene_40"),
            InlineKeyboardButton("🎞 60s (6 scenes)", callback_data="mode_scene_60"),
        ],
        [InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel")],
    ])
    await message.reply_text(
        "🎬 *Single clip or multi-scene?*\n\n"
        "• *Single clip* — one image → one video\n"
        "• *Multi-scene* — I decompose into interconnected cinematic scenes. "
        "Each gets its own camera angle, lighting, depth layers, motion. "
        "You approve images first → then videos → then post.",
        parse_mode="Markdown",
        reply_markup=kb,
    )


async def _show_scene_plan(message, ctx: ContextTypes.DEFAULT_TYPE, scenes: list[dict]):
    lines = ["🎞 *Scene breakdown:*\n"]
    for i, s in enumerate(scenes):
        lines.append(
            f"*Scene {i + 1}* — {s.get('duration_sec', '?')}s\n"
            f"📷 {s.get('camera_angle', '')}\n"
            f"💡 {s.get('lighting', '')}\n"
            f"🎨 {s.get('palette', '')}\n"
        )
    await message.reply_text("\n".join(lines), parse_mode="Markdown")
    await _ask_image_model(message, ctx)


async def _generate_multiscene_images(message, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.user_data.get("mode") != "multiscene":
        log.error("[guardrail] _generate_multiscene_images called with mode=%s — aborting", ctx.user_data.get("mode"))
        await message.reply_text("❌ Internal routing error: scene image gen called in non-multiscene mode. Send /new.")
        return
    scenes = ctx.user_data.get("scenes", [])
    model = ctx.user_data.get("image_model", DEFAULT_IMAGE_MODEL)
    all_paths = []

    await message.reply_text(
        f"🎨 Generating {len(scenes)} scene images with *{model}*...\n"
        f"_(~30–90s per scene — Playwright browser automation)_",
        parse_mode="Markdown",
    )

    for i, scene in enumerate(scenes):
        raw_prompt = (
            scene.get("image_prompt")
            or scene.get("prompt")
            or scene.get("description")
            or ""
        )
        log.info("[scene-prompt] idx=%d raw_image_prompt=%r", i + 1, raw_prompt[:120])
        if not raw_prompt:
            log.warning("[scene-prompt] idx=%d raw_prompt EMPTY — full scene dict: %s", i + 1, scene)
        enriched = enrich_cinematic_prompt(
            raw_prompt,
            scene.get("camera_angle", ""),
            scene.get("motion", ""),
            scene.get("lighting", ""),
            scene.get("depth_notes", ""),
        )
        log.info("[scene-prompt] idx=%d enriched=%r", i + 1, enriched[:150])
        await message.reply_text(f"🖼 Scene {i + 1}/{len(scenes)}...")
        ok, info = credits_mod.charge(model, kind="image")
        if not ok:
            await message.reply_text(f"⛔ Credit cap reached at scene {i + 1}. Stopping.")
            break
        try:
            def _gen(p=enriched, m=model):
                g = BrowserImageGenerator()
                return g.generate(p, model=m, count=1)
            paths = await asyncio.to_thread(_gen)
            img_path = paths[0] if paths else None
            all_paths.append(img_path)
            # Send immediately — don't wait for all scenes
            if img_path and os.path.exists(img_path):
                with open(img_path, "rb") as f:
                    await message.reply_photo(photo=f, caption=f"✅ Scene {i + 1}/{len(scenes)} ready")
            else:
                await message.reply_text(f"⚠️ Scene {i + 1} image missing after gen.")
        except Exception as e:
            credits_mod.refund(model, kind="image")
            await message.reply_text(f"❌ Scene {i + 1} image failed: {str(e)[:200]}")
            all_paths.append(None)

    ctx.user_data["scene_images"] = all_paths
    await _show_scene_images(message, ctx, all_paths, resend=False)


async def _show_scene_images(message, ctx: ContextTypes.DEFAULT_TYPE, paths: list, resend: bool = True):
    scenes = ctx.user_data.get("scenes", [])
    if resend:
        for i, p in enumerate(paths):
            label = scenes[i].get("camera_angle", f"Scene {i + 1}") if i < len(scenes) else f"Scene {i + 1}"
            if p and os.path.exists(p):
                with open(p, "rb") as f:
                    await message.reply_photo(photo=f, caption=f"Scene {i + 1}: {label}")
            else:
                await message.reply_text(f"⚠️ Scene {i + 1} image missing.")

    redo_btns = [InlineKeyboardButton(f"🔄 {i + 1}", callback_data=f"regenerate_scene_0{i+1}") for i in range(len(paths))]
    kb_rows = [redo_btns[j:j+4] for j in range(0, len(redo_btns), 4)]
    kb_rows.append([
        InlineKeyboardButton("✅ APPROVE_IMAGES", callback_data="approve_images"),
        InlineKeyboardButton("🔄 CHANGE_IMAGE_MODEL", callback_data="change_image_model"),
    ])
    kb_rows.append([InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel")])
    await message.reply_text(
        "🖼 *Scene images ready!*\nApprove all or redo individual scenes.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb_rows),
    )


async def _generate_multiscene_videos(message, ctx: ContextTypes.DEFAULT_TYPE):
    scenes = ctx.user_data.get("scenes", [])
    model_key = ctx.user_data.get("model_key", DEFAULT_MODEL_KEY)
    model_slug = resolve_model(model_key)
    video_paths, video_urls, video_errors = [], [], []

    await message.reply_text(
        f"🎬 Generating {len(scenes)} scene videos with *{model_slug}*...",
        parse_mode="Markdown",
    )

    scene_images = ctx.user_data.get("scene_images", [])

    for i, scene in enumerate(scenes):
        video_prompt = scene.get("video_prompt") or scene.get("image_prompt", "")
        ok, info = credits_mod.charge(model_slug, kind="video")
        if not ok:
            await message.reply_text(f"⛔ Credit cap at scene {i + 1}. Stopping.")
            break

        await message.reply_text(f"🎬 Scene {i + 1}/{len(scenes)}: {scene.get('camera_angle', '')}...")

        # Use approved image for this scene as reference keyframe
        img_path = scene_images[i] if i < len(scene_images) else None
        api_image_url = None
        if img_path and os.path.exists(img_path):
            try:
                api_image_url = await asyncio.to_thread(_upload_image, img_path)
                log.info("[scene-video] scene=%d image_ref uploaded: %s", i+1, api_image_url)
            except Exception as upload_err:
                log.warning("[scene-video] scene=%d image upload failed: %s", i+1, upload_err)

        scene_dur = scene.get("duration_sec") or None
        log.info("[route] multiscene video scene=%d prompt=%s dur=%s model=%s img=%s", i+1, video_prompt[:60], scene_dur, model_slug, bool(api_image_url))
        fallback_slug = "dop-turbo" if model_slug != "dop-turbo" else "dop"
        try:
            video_url = await asyncio.to_thread(generate_video, video_prompt, api_image_url, model_slug, scene_dur, fallback_slug)
        except Exception as e:
            credits_mod.refund(model_slug, kind="video")
            reason = str(e)[:200]
            log.error("[scene-video] fail scene=%d reason=%s", i+1, reason)
            await message.reply_text(f"❌ Scene {i + 1} video failed: {reason}")
            video_paths.append(None)
            video_urls.append(None)
            video_errors.append(reason)
            continue

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        vpath = os.path.join(VIDEOS_DIR, f"scene_{i + 1}_{timestamp}.mp4")
        try:
            await asyncio.to_thread(download_video, video_url, vpath)
            log.info("[scene-video] success scene=%d", i+1)
            video_paths.append(vpath)
            video_urls.append(video_url)
            video_errors.append(None)
        except Exception as e:
            credits_mod.refund(model_slug, kind="video")
            reason = f"download failed: {str(e)[:160]}"
            log.error("[scene-video] fail scene=%d reason=%s", i+1, reason)
            await message.reply_text(f"❌ Scene {i + 1} download failed: {e}")
            video_paths.append(None)
            video_urls.append(None)
            video_errors.append(reason)

    n_ok = sum(1 for p in video_paths if p and os.path.exists(p))
    n_fail = len(video_paths) - n_ok
    log.info("[scene-video] summary success=%d fail=%d model=%s", n_ok, n_fail, model_slug)

    ctx.user_data["scene_video_paths"] = video_paths
    ctx.user_data["scene_video_urls"] = video_urls
    ctx.user_data["scene_video_errors"] = video_errors
    await _show_scene_videos(message, ctx, video_paths, video_errors, model_slug)


async def _show_scene_videos(message, ctx: ContextTypes.DEFAULT_TYPE, paths: list, errors: list = None, model_slug: str = ""):
    if errors is None:
        errors = [None] * len(paths)

    n_ok = sum(1 for p in paths if p and os.path.exists(p))

    if n_ok == 0:
        last_err = next((e for e in reversed(errors) if e), "unknown error")
        alt = "dop-turbo" if model_slug != "dop-turbo" else "dop"
        await message.reply_text(
            f"❌ All scene videos failed for model `{model_slug}`.\nLast error: {last_err[:300]}\n\n"
            f"Try a different model or /new to restart.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(f"🔄 Retry with {alt}", callback_data=f"model_{alt}"),
                InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel"),
            ]]),
        )
        return

    for i, (p, err) in enumerate(zip(paths, errors)):
        if p and os.path.exists(p):
            try:
                with open(p, "rb") as f:
                    await message.reply_video(video=f, caption=f"Scene {i + 1}")
            except Exception:
                await message.reply_text(f"Scene {i + 1}: saved at `{p}`", parse_mode="Markdown")
        else:
            reason = err or "unknown error"
            await message.reply_text(f"❌ Scene {i + 1} failed: {reason}")

    ok_indices = [i for i, p in enumerate(paths) if p and os.path.exists(p)]
    regen_btns = [InlineKeyboardButton(f"🔄 {i + 1}", callback_data=f"regenerate_video_scene_0{i+1}") for i in ok_indices]
    kb_rows = [regen_btns[j:j+4] for j in range(0, len(regen_btns), 4)]
    kb_rows.append([
        InlineKeyboardButton("✅ APPROVE_VIDEO", callback_data="approve_video"),
        InlineKeyboardButton("🔄 CHANGE_VIDEO_MODEL", callback_data="change_video_model"),
    ])
    kb_rows.append([
        InlineKeyboardButton("🚀 FINAL_APPROVE → Post", callback_data="final_share"),
        InlineKeyboardButton("⛔ Cancel", callback_data="brief_cancel"),
    ])
    n_fail = len(paths) - n_ok
    summary = f"🎬 *{n_ok}/{len(paths)} scene videos ready*"
    if n_fail:
        summary += f" ({n_fail} failed)"
    summary += "\nRegenerate individual scenes, approve, or final approve to post."
    await message.reply_text(
        summary,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb_rows),
    )


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("ERROR: TELEGRAM_BOT_TOKEN not set in .env")
        sys.exit(1)

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("prompts", cmd_prompts))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("credits", cmd_credits))
    app.add_handler(CommandHandler("visuals", cmd_visuals))
    app.add_handler(CommandHandler("story", cmd_story))
    app.add_handler(CommandHandler("studio", cmd_studio))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    log.info("Smart bot starting... (Ctrl+C to stop)")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    _pidfile = Path(__file__).parent / "telegram_bot.pid"
    _mypid = os.getpid()
    if _pidfile.exists():
        _old = int(_pidfile.read_text().strip())
        try:
            os.kill(_old, 0)
            print(f"ERROR: another instance already running (PID {_old}). Exiting.")
            sys.exit(1)
        except ProcessLookupError:
            pass  # stale pidfile
    _pidfile.write_text(str(_mypid))
    try:
        main()
    finally:
        _pidfile.unlink(missing_ok=True)
