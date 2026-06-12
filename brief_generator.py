"""
Brief generator — LLM returns N cinematic brief variations for a user's idea.

Uses OpenRouter (primary). Anthropic direct API has no credit on this account.

Each brief is a short creative treatment the user can pick from. Selected brief
flows downstream into image generation → video generation.

Input: raw idea (text), optional reference image (bytes + media type), or link.
Output: list of dicts, each shaped:
    {
      "id":           "1",                # 1..N
      "title":        "Neon Tokyo Sprint",
      "hook":         "1-line hook",
      "treatment":    "3-5 sentences",
      "image_prompt": "text-to-image prompt",
      "video_prompt": "Higgsfield text-to-video prompt",
      "camera":       "camera move",
      "palette":      "3-4 color words"
    }
"""
import base64
import json
import os
import re

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

import requests

OR_KEY = os.getenv("OPENROUTER_API_KEY", "")
DEBUG_NO_OPENROUTER = os.getenv("DEBUG_NO_OPENROUTER") == "1"
OR_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
OR_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM = """You are a creative director for short-form AI video. Given the user's idea
(text, image reference, or link), produce DISTINCT creative briefs the user can choose between.

Each brief should be a different angle on the same idea — not minor tweaks. Vary:
- Setting / location
- Camera approach (handheld vs drone vs orbit vs static)
- Mood (aspirational vs gritty vs dreamy vs kinetic)
- Lighting (golden hour vs neon vs studio vs overcast)

Output STRICT JSON only. No prose. No markdown fences.
Schema:
{
  "briefs": [
    {
      "id": "1",
      "title": "4-6 word title",
      "hook": "1-line hook for first 2 seconds",
      "treatment": "3-5 sentence treatment — what happens, look, mood",
      "image_prompt": "text-to-image prompt for the opening frame, detailed, under 100 words",
      "video_prompt": "Higgsfield text-to-video prompt, cinematic, under 120 words",
      "camera": "camera movement",
      "palette": "3-4 color descriptors"
    }
  ]
}"""


def _extract_json(text: str) -> dict:
    text = text.strip()
    # strip markdown fences
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise RuntimeError(f"No JSON object in model output: {text[:300]}")
    return json.loads(m.group(0))


def _chat(messages: list, max_tokens: int = 3500) -> str:
    if not OR_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set")
    headers = {
        "Authorization": f"Bearer {OR_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://influnexus.com",
        "X-Title": "Hicksville Video Autopilot",
    }
    payload = {
        "model": OR_MODEL,
        "max_tokens": max_tokens,
        "temperature": 0.9,
        "messages": messages,
        "reasoning": {"exclude": True},
    }
    r = requests.post(OR_URL, headers=headers, json=payload, timeout=120)
    r.raise_for_status()
    data = r.json()
    return data["choices"][0]["message"]["content"]


_STUB_BRIEF = lambda idea, i: {
    "id": str(i),
    "title": f"Test Brief {i} (no OpenRouter)",
    "hook": f"Hook for: {idea}",
    "treatment": f"Test treatment {i}.",
    "image_prompt": f"Test image prompt {i}.",
    "video_prompt": f"Test video prompt {i}.",
    "camera": "static",
    "palette": "test",
}


def briefs_from_text(idea: str, n: int = 4) -> list[dict]:
    if DEBUG_NO_OPENROUTER:
        return [_STUB_BRIEF(idea, i + 1) for i in range(n)]
    user_msg = (
        f"User's idea:\n{idea}\n\n"
        f"Generate {n} distinct creative briefs. Output JSON only."
    )
    out = _chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user_msg},
    ])
    data = _extract_json(out)
    return data.get("briefs", [])[:n]


def briefs_from_image(image_bytes: bytes, media_type: str = "image/jpeg",
                      user_note: str = "", n: int = 4) -> list[dict]:
    """Use OpenRouter multimodal — model must accept image_url/data URIs (Claude Sonnet does)."""
    if DEBUG_NO_OPENROUTER:
        return [_STUB_BRIEF(user_note or "image", i + 1) for i in range(n)]
    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    data_url = f"data:{media_type};base64,{b64}"
    text = (
        f"Use this reference image as the visual anchor. "
        f"Generate {n} distinct creative briefs that each recreate or riff on its style."
    )
    if user_note:
        text += f"\n\nUser note: {user_note}"
    text += "\n\nOutput JSON only."

    out = _chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": data_url}},
            {"type": "text", "text": text},
        ]},
    ])
    data = _extract_json(out)
    return data.get("briefs", [])[:n]


def briefs_from_link(url: str, user_note: str = "", n: int = 4) -> list[dict]:
    if DEBUG_NO_OPENROUTER:
        return [_STUB_BRIEF(url, i + 1) for i in range(n)]
    platform = _detect_platform(url)
    user_msg = (
        f"Reference link on {platform}: {url}\n"
        f"{('User note: ' + user_note) if user_note else ''}\n\n"
        f"Infer the likely style and generate {n} distinct creative briefs. "
        "Output JSON only."
    )
    out = _chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user_msg},
    ])
    data = _extract_json(out)
    return data.get("briefs", [])[:n]


def refine_brief(brief: dict, changes: str) -> dict:
    """Apply user-requested changes to a brief — return updated brief, same schema."""
    if DEBUG_NO_OPENROUTER:
        return {**brief, "treatment": f"[refined stub] {changes}"}
    user_msg = (
        f"Existing brief (JSON):\n{json.dumps(brief, indent=2)}\n\n"
        f"User wants these changes:\n{changes}\n\n"
        "Return the updated brief as a single JSON object with the same keys "
        "(id, title, hook, treatment, image_prompt, video_prompt, camera, palette). "
        "Output JSON only, no prose, no code fences."
    )
    out = _chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user_msg},
    ], max_tokens=1500)
    data = _extract_json(out)
    if "briefs" in data and isinstance(data["briefs"], list) and data["briefs"]:
        return data["briefs"][0]
    return data


def _detect_platform(url: str) -> str:
    if "instagram.com" in url: return "Instagram"
    if "youtube.com" in url or "youtu.be" in url: return "YouTube"
    if "tiktok.com" in url: return "TikTok"
    if "linkedin.com" in url: return "LinkedIn"
    return "Unknown"


if __name__ == "__main__":
    import sys
    idea = " ".join(sys.argv[1:]) or "a real estate ad for a luxury villa in Goa"
    for i, b in enumerate(briefs_from_text(idea, n=3), 1):
        print(f"\n--- Brief {i}: {b.get('title')} ---")
        print(f"Hook:      {b.get('hook')}")
        print(f"Treatment: {b.get('treatment')}")
        print(f"Camera:    {b.get('camera')}")
        print(f"Palette:   {b.get('palette')}")
