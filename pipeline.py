"""
Video pipeline: generate → approve → post to Instagram + LinkedIn.

Steps:
  1. Claude picks a topic and writes a video prompt + captions
  2. Telegram sends draft for human approval
  3. On approval: Higgsfield generates the video
  4. Video is downloaded locally
  5. Posted to Instagram as a Reel
  6. Posted to LinkedIn as a native video post
  7. Telegram confirmation sent
"""
import os
import tempfile
from datetime import datetime

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

_REQUIRED = {
    "INSTAGRAM_ACCESS_TOKEN": "Instagram Graph API token",
    "INSTAGRAM_ACCOUNT_ID": "Instagram Business Account ID",
    "LINKEDIN_ACCESS_TOKEN": "LinkedIn OAuth access token",
    "LINKEDIN_PERSON_URN": "LinkedIn person URN (run python linkedin_auth.py)",
}

def _validate_env():
    # Skip validation when both platforms disabled (generate-only mode)
    skip_li = os.getenv("SKIP_LINKEDIN", "").lower() in ("true", "1", "yes")
    skip_ig = os.getenv("SKIP_INSTAGRAM", "").lower() in ("true", "1", "yes")
    if skip_li and skip_ig:
        return
    missing = [
        f"  {var} — {desc}"
        for var, desc in _REQUIRED.items()
        if not os.getenv(var) or os.getenv(var) in ("", "urn:li:person:None")
    ]
    if missing:
        raise RuntimeError(
            "Missing required environment variables:\n" + "\n".join(missing)
        )

_validate_env()

from content_generator import ContentGenerator, suggest_topic
from higgsfield_client import generate_video, download_video
from instagram_client import post_reel
from linkedin_video_client import post_video
from telegram_notifier import send, request_approval
import credits as credits_mod

MAX_RETRIES = 3
VIDEOS_DIR = os.path.join(os.path.dirname(__file__), "generated_videos")
os.makedirs(VIDEOS_DIR, exist_ok=True)

_cg = ContentGenerator()


def _skip(key: str) -> bool:
    return os.getenv(key, "false").lower() == "true"


def run(topic: str = None) -> None:
    """Run one full video generation + posting cycle."""
    now = datetime.utcnow().isoformat(timespec="seconds")
    print(f"\n[Pipeline] Starting at {now} UTC")

    for attempt in range(MAX_RETRIES):
        # 1. Generate content via ContentGenerator
        if not topic:
            topic = suggest_topic()
        print(f"[Pipeline] Topic: {topic}")

        try:
            content = _cg.generate_content(topic)
        except Exception as e:
            msg = f"Could not generate content for topic '{topic}': {type(e).__name__}: {e}"
            print(f"[Pipeline] {msg}")
            send(f"Could not generate content\n{msg}")
            return

        video_prompt = content["video_prompt"]
        ig_caption = content["ig_caption"]
        li_caption = content["li_caption"]
        print(f"[Pipeline] Video prompt:\n{video_prompt}\n")

        # 2. Telegram approval (optional)
        if _skip("SKIP_TELEGRAM"):
            action = "approve"
        else:
            action = request_approval(topic, video_prompt, ig_caption, li_caption)

        if action == "approve":
            break
        elif action == "regenerate":
            print(f"[Pipeline] Regenerating (attempt {attempt + 1}/{MAX_RETRIES})...")
            topic = None  # pick new topic on regenerate
            continue
        else:  # skip
            print("[Pipeline] Skipped by user.")
            send("⛔ Video post skipped.")
            return
    else:
        print("[Pipeline] Max retries reached — skipping.")
        send("⚠️ Max regenerations reached. Skipping this cycle.")
        return

    # 3. Generate video via Higgsfield
    _vid_model = "kling-3.0"
    _vid_cost = credits_mod.cost_for(_vid_model)
    ok, _cr = credits_mod.charge(_vid_model, "video")
    if not ok:
        send(f"⚠️ Credit cap reached ({_cr['used']}/{_cr['cap']}). Skipping generation.")
        print(f"[Pipeline] Credit cap reached — aborting.")
        return
    send(f"🎬 Generating video for: *{topic}*\nPrompt: _{video_prompt[:120]}..._\n💳 -{_vid_cost} credits (used {_cr['used']}/{_cr['cap']})")
    try:
        video_url = generate_video(video_prompt, model=_vid_model, duration=10)
    except Exception as e:
        credits_mod.refund(_vid_model, "video")
        send(f"❌ Higgsfield generation failed: {e}")
        print(f"[Pipeline] Higgsfield error: {e}")
        return

    # 4. Download video locally (needed for LinkedIn upload)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    video_path = os.path.join(VIDEOS_DIR, f"video_{timestamp}.mp4")
    try:
        download_video(video_url, video_path)
    except Exception as e:
        send(f"❌ Video download failed: {e}")
        print(f"[Pipeline] Download error: {e}")
        return

    results = []

    # 5. Post to Instagram
    if not _skip("SKIP_INSTAGRAM"):
        try:
            media_id = post_reel(video_url, ig_caption)
            results.append(f"✅ Instagram Reel posted (ID: {media_id})")
        except Exception as e:
            results.append(f"❌ Instagram failed: {e}")
            print(f"[Pipeline] Instagram error: {e}")
    else:
        results.append("⏭️ Instagram skipped (SKIP_INSTAGRAM=true)")

    # 6. Post to LinkedIn
    if not _skip("SKIP_LINKEDIN"):
        try:
            post_urn = post_video(video_path, li_caption)
            results.append(f"✅ LinkedIn video posted ({post_urn})")
        except Exception as e:
            results.append(f"❌ LinkedIn failed: {e}")
            print(f"[Pipeline] LinkedIn error: {e}")
    else:
        results.append("⏭️ LinkedIn skipped (SKIP_LINKEDIN=true)")

    # 7. Summary notification
    summary = f"📊 *Video Post Summary*\nTopic: {topic}\n\n" + "\n".join(results)
    send(summary)
    print(f"[Pipeline] Done.\n{summary}")
