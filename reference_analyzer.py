"""
Reference analyzer — uses Claude Vision to analyze user-provided references
(images, Instagram/YouTube links, or text descriptions) and turn them into
Higgsfield-ready video prompts.
"""
import base64
import os
import re

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

import anthropic
import requests

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

ANALYZE_IMAGE_SYSTEM = """You are an expert video director analyzing reference images for AI video generation.
Your job is to study the reference and produce a detailed, Higgsfield-ready video prompt that recreates the same look, mood, and motion.

Analyze:
- Subject (people, products, objects)
- Setting/environment
- Lighting style (natural, studio, golden hour, neon, etc.)
- Color palette
- Camera angle and movement (static, pan, dolly, orbit, drone)
- Mood/atmosphere
- Visual style (cinematic, documentary, commercial, etc.)

Then write a single cinematic prompt (under 150 words) optimized for Higgsfield."""

ANALYZE_LINK_SYSTEM = """You are an expert at decoding social media video references.
The user shared a link from Instagram/YouTube/TikTok/LinkedIn. Based on the URL and any caption/title context, infer what the video likely shows and write a Higgsfield-ready prompt that would recreate a similar style.

Be specific about:
- Likely subject and setting
- Camera movement and framing
- Lighting and color grading
- Pacing and energy

Output a single cinematic prompt under 150 words."""

ANALYZE_TEXT_SYSTEM = """You are an expert video director.
The user described a video they want. Turn their description into a polished, Higgsfield-ready cinematic prompt under 150 words.

Add concrete details about lighting, camera movement, mood, and visual style if missing."""

REFINE_SYSTEM = """You are refining an AI video prompt based on user feedback.
The user wants changes (e.g. swap a brand, change a character, adjust the setting).
Apply their changes to the existing prompt while keeping everything else the same.
Output only the new prompt, no explanation. Keep under 150 words."""


def analyze_image(image_bytes: bytes, media_type: str = "image/jpeg", user_note: str = "") -> str:
    """Analyze an image reference using Claude Vision and return a video prompt."""
    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    user_text = "Analyze this reference image and write a cinematic video prompt that recreates its style."
    if user_note:
        user_text += f"\n\nUser's notes: {user_note}"

    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=ANALYZE_IMAGE_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": user_text},
                ],
            }
        ],
    )
    return msg.content[0].text.strip()


def analyze_link(url: str, user_note: str = "") -> str:
    """Analyze a social media link and return a video prompt."""
    platform = _detect_platform(url)
    context = f"Platform: {platform}\nURL: {url}"
    if user_note:
        context += f"\n\nUser's notes: {user_note}"

    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=ANALYZE_LINK_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": (
                    f"{context}\n\n"
                    "Based on this reference, write a cinematic Higgsfield-ready video prompt."
                ),
            }
        ],
    )
    return msg.content[0].text.strip()


def analyze_text(description: str) -> str:
    """Turn a user's text description into a polished video prompt."""
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=ANALYZE_TEXT_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": f"Description: {description}\n\nWrite the video prompt.",
            }
        ],
    )
    return msg.content[0].text.strip()


def refine_prompt(current_prompt: str, user_changes: str) -> str:
    """Apply user-requested changes to an existing prompt."""
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=REFINE_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Current prompt:\n{current_prompt}\n\n"
                    f"User wants these changes:\n{user_changes}\n\n"
                    "Output the updated prompt."
                ),
            }
        ],
    )
    return msg.content[0].text.strip()


def generate_caption(prompt: str, platform: str = "Instagram") -> str:
    """Generate a social caption matching the video prompt."""
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=300,
        system=(
            "Write a short, engaging social media caption for a video post. "
            "Open with a bold hook, end with a CTA, include 6-8 relevant hashtags. "
            "Keep under 150 words."
        ),
        messages=[
            {
                "role": "user",
                "content": f"Platform: {platform}\nVideo prompt: {prompt}\n\nWrite the caption.",
            }
        ],
    )
    return msg.content[0].text.strip()


def _detect_platform(url: str) -> str:
    if "instagram.com" in url:
        return "Instagram"
    if "youtube.com" in url or "youtu.be" in url:
        return "YouTube"
    if "tiktok.com" in url:
        return "TikTok"
    if "linkedin.com" in url:
        return "LinkedIn"
    return "Unknown"


def is_url(text: str) -> bool:
    """Check if text contains a URL."""
    return bool(re.search(r"https?://\S+", text))


def extract_url(text: str) -> str:
    """Extract the first URL from text."""
    match = re.search(r"https?://\S+", text)
    return match.group(0) if match else ""
