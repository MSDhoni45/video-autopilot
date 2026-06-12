import json
import os
import re

import requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

OR_KEY = os.getenv("OPENROUTER_API_KEY", "")
DEBUG_NO_OPENROUTER = os.getenv("DEBUG_NO_OPENROUTER") == "1"
OR_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
OR_URL = "https://openrouter.ai/api/v1/chat/completions"

_SCENE_SYSTEM = """You are a cinematic director and AI video prompt engineer.
Given a brief and total duration, decompose the video into interconnected scenes.
Each scene must feel like a professional cinematographer shot it — real depth, layered foreground/background, not flat or AI-looking.

Requirements per scene object:
- image_prompt: full prompt for still image gen — include subject detail, foreground elements, background layers, bokeh, depth of field, lens type, color grade, mood, time of day. Min 3 sentences.
- video_prompt: short animation instruction (camera motion, subject movement, atmosphere). Max 2 sentences.
- camera_angle: specific angle (e.g. "low-angle wide shot", "extreme close-up", "dutch-angle medium")
- motion: camera + subject motion (e.g. "slow dolly forward, leaves swaying", "static frame, smoke drifting")
- lighting: lighting setup (e.g. "golden hour backlight, lens flare", "hard industrial overhead, rim light")
- depth_notes: depth layers (e.g. "blurred foreground grass, sharp subject mid, soft bokeh city lights bg")
- duration_sec: integer seconds for this clip
- palette: color grade (e.g. "warm teal-orange cinematic", "desaturated cool blue-grey")

Scenes must flow as one narrative — consistent subject identity, evolving camera angles, connected story arc. Same palette throughout.

Return ONLY a valid JSON array. No explanation, no markdown fences."""

_BRIEF_SYSTEM = """You are a creative director for short-form AI video.
Given a topic, produce ONE cinematic brief.

Return STRICT JSON only. No prose. No markdown fences.
Schema:
{
  "title": "4-6 word title",
  "hook": "1-line hook for first 2 seconds",
  "treatment": "3-5 sentence treatment — what happens, look, mood",
  "image_prompt": "text-to-image prompt for opening frame, detailed, under 100 words",
  "video_prompt": "Higgsfield text-to-video prompt, cinematic, under 120 words",
  "camera": "camera movement",
  "palette": "3-4 color descriptors",
  "motion": "overall motion feel"
}"""


def _chat(system: str, user: str, max_tokens: int = 3000) -> str:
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
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "reasoning": {"exclude": True},
    }
    resp = requests.post(OR_URL, headers=headers, json=payload, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"OpenRouter error {resp.status_code}: {resp.text[:300]}")
    return resp.json()["choices"][0]["message"]["content"]


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def topic_to_brief(topic: str) -> dict:
    """Topic string → single cinematic brief dict."""
    if DEBUG_NO_OPENROUTER:
        return {
            "title": "Test brief (no OpenRouter)",
            "hook": f"Hook for: {topic}",
            "script": f"Short test script using topic: {topic}",
        }
    raw = _chat(_BRIEF_SYSTEM, f"Topic: {topic}")
    raw = _strip_fences(raw)
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        raise RuntimeError(f"No JSON in brief response: {raw[:300]}")
    return json.loads(m.group(0))


def decompose_to_scenes(brief: dict, total_duration: int = 40) -> list[dict]:
    n = max(2, total_duration // 10)

    brief_text = "\n".join([
        f"Title: {brief.get('title', '')}",
        f"Hook: {brief.get('hook', '')}",
        f"Treatment: {brief.get('treatment', '')}",
        f"Camera: {brief.get('camera', '')}",
        f"Palette: {brief.get('palette', '')}",
        f"Motion: {brief.get('motion', '')}",
    ])

    raw = _chat(
        _SCENE_SYSTEM,
        (
            f"Brief:\n{brief_text}\n\n"
            f"Total duration: {total_duration}s | Scenes: {n}\n\n"
            f"Decompose into {n} interconnected cinematic scenes. Return ONLY the JSON array."
        ),
        max_tokens=3000,
    )

    raw = _strip_fences(raw)
    # extract JSON array
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if m:
        raw = m.group(0)

    scenes = json.loads(raw)
    if not isinstance(scenes, list) or len(scenes) == 0:
        raise ValueError("LLM returned empty or invalid scene list")

    for s in scenes:
        try:
            s["duration_sec"] = int(s.get("duration_sec", total_duration // n))
        except (TypeError, ValueError):
            s["duration_sec"] = total_duration // n

    return scenes


def topic_to_brief_and_scenes(topic: str, total_duration: int = 40) -> tuple[dict, list[dict]]:
    """
    Convenience: topic → (brief, scenes).
    Use this as the single entry point from the bot.
    """
    if DEBUG_NO_OPENROUTER:
        brief = {
            "title": "Test brief (no OpenRouter)",
            "hook": f"Hook for: {topic}",
            "script": f"Short test script using topic: {topic}",
        }
        scenes = [
            {"scene": 1, "prompt": f"Scene 1 for {topic}", "duration_sec": 10},
            {"scene": 2, "prompt": f"Scene 2 for {topic}", "duration_sec": 10},
        ]
        return brief, scenes
    brief = topic_to_brief(topic)
    scenes = decompose_to_scenes(brief, total_duration)
    return brief, scenes


def enrich_cinematic_prompt(raw_prompt: str, camera: str, motion: str, lighting: str, depth: str) -> str:
    """Merge scene metadata into one rich image generation prompt."""
    parts = [
        raw_prompt.rstrip("."),
        f"Camera: {camera}",
        f"Motion: {motion}",
        f"Lighting: {lighting}",
        f"Depth layers: {depth}",
        "Photorealistic, cinematic, shot on ARRI Alexa, anamorphic lens, high production value, no AI artifacts",
    ]
    return ". ".join(p for p in parts if p.strip())
