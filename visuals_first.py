"""
Visuals-first mode — reverse flow.

Normal flow: idea → brief → image → video.
Visuals-first: idea → image(s) → pick image → BRIEF DERIVED from the image → video.

After user picks a generated image, we hand it to vision analysis and produce:
  - treatment
  - video_prompt (animation direction that fits the frame)
  - hook / title

So the final video is anchored to the visual the user already blessed, not an
abstract brief.
"""
import base64
import json
import os
import re

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

import requests

from brief_generator import _extract_json

OR_KEY = os.getenv("OPENROUTER_API_KEY", "")
DEBUG_NO_OPENROUTER = os.getenv("DEBUG_NO_OPENROUTER") == "1"
OR_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
OR_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM = """You are a creative director. The user picked this frame as the anchor for their video.
Your job: derive the creative treatment and video prompt FROM this image.

Analyze the frame for subject, lighting, framing, mood. Then write animation direction
that extends the frame into 5-8 seconds of motion. Camera should move naturally given the composition.

Output STRICT JSON:
{
  "title":        "4-6 word title",
  "hook":         "1-line hook",
  "treatment":    "3-5 sentence treatment anchored to this frame",
  "video_prompt": "Higgsfield text-to-video prompt under 120 words, describing motion that makes sense for this image",
  "camera":       "camera movement",
  "palette":      "3-4 color descriptors"
}"""


def brief_from_image(image_path: str, user_idea: str = "") -> dict:
    if DEBUG_NO_OPENROUTER:
        return {
            "title": "Test Brief (no OpenRouter)",
            "hook": f"Hook for: {user_idea or image_path}",
            "treatment": "stub treatment",
            "video_prompt": "stub video prompt",
            "camera": "static",
            "palette": "test",
        }
    if not OR_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set")
    with open(image_path, "rb") as f:
        b64 = base64.standard_b64encode(f.read()).decode()
    mime = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"

    content = [
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        {"type": "text", "text": (
            f"User's original idea: {user_idea or '(none given)'}\n\n"
            "Derive the treatment and video prompt from this frame. Output JSON only."
        )},
    ]
    headers = {
        "Authorization": f"Bearer {OR_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://influnexus.com",
        "X-Title": "Hicksville Visuals-First",
    }
    payload = {
        "model": OR_MODEL,
        "max_tokens": 1500,
        "temperature": 0.8,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": content},
        ],
        "reasoning": {"exclude": True},
    }
    r = requests.post(OR_URL, headers=headers, json=payload, timeout=120)
    r.raise_for_status()
    out = r.json()["choices"][0]["message"]["content"]
    data = _extract_json(out)
    # Unwrap if wrapped
    if "briefs" in data and isinstance(data["briefs"], list) and data["briefs"]:
        return data["briefs"][0]
    return data
