"""
Reel / short-form video analyzer.

Given a URL (Instagram Reel, TikTok, YouTube Short), downloads the video via yt-dlp,
extracts N evenly-spaced keyframes via ffmpeg, and feeds them to a vision model for
analysis. Output: structured brief data the user can turn into their own version.

Usage:
    from reel_analyzer import analyze_reel
    briefs = analyze_reel("https://www.instagram.com/reel/ABC/", n_briefs=4)
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

import requests

from brief_generator import SYSTEM as BRIEF_SYSTEM, _extract_json

OR_KEY = os.getenv("OPENROUTER_API_KEY", "")
DEBUG_NO_OPENROUTER = os.getenv("DEBUG_NO_OPENROUTER") == "1"
OR_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
OR_URL = "https://openrouter.ai/api/v1/chat/completions"

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, ".reel_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

FRAME_COUNT = 5


def _download_video(url: str) -> str:
    """Download reel via yt-dlp. Returns local path."""
    from yt_dlp import YoutubeDL
    out_tpl = os.path.join(CACHE_DIR, f"reel_{uuid.uuid4().hex[:8]}.%(ext)s")
    opts = {
        "outtmpl": out_tpl,
        "format": "mp4/best[ext=mp4]/best",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
        # yt-dlp may swap ext; find actual file
        stem = os.path.splitext(path)[0]
        for ext in (".mp4", ".webm", ".mkv", ".mov"):
            if os.path.exists(stem + ext):
                return stem + ext
        return path


def _extract_frames(video_path: str, n: int = FRAME_COUNT) -> list[str]:
    """Extract N evenly-spaced frames via ffmpeg. Returns list of local PNG paths."""
    # Probe duration
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", video_path],
        capture_output=True, text=True,
    )
    try:
        dur = float(probe.stdout.strip())
    except ValueError:
        dur = 10.0

    stem = os.path.splitext(video_path)[0]
    paths = []
    for i in range(n):
        t = max(0.1, (dur / (n + 1)) * (i + 1))
        out = f"{stem}_frame_{i}.jpg"
        r = subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", video_path,
             "-frames:v", "1", "-q:v", "3", "-vf", "scale=800:-1", out],
            capture_output=True,
        )
        if r.returncode == 0 and os.path.exists(out):
            paths.append(out)
    return paths


def _vision_brief(frame_paths: list[str], user_note: str, n_briefs: int) -> list[dict]:
    """Send frames + prompt to vision model, return list of briefs (JSON schema)."""
    if not OR_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    content = []
    for p in frame_paths:
        with open(p, "rb") as f:
            b64 = base64.standard_b64encode(f.read()).decode()
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
        })
    text = (
        f"These {len(frame_paths)} frames come from a single short-form video (reel / short).\n"
        f"Decode its style: subject, setting, lighting, camera movement, pacing, mood, color palette.\n"
        f"Then generate {n_briefs} DISTINCT creative briefs that would recreate or riff on this reel in my own way.\n"
    )
    if user_note:
        text += f"\nUser note: {user_note}\n"
    text += "\nOutput JSON only, matching the schema."
    content.append({"type": "text", "text": text})

    headers = {
        "Authorization": f"Bearer {OR_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://influnexus.com",
        "X-Title": "Hicksville Reel Analyzer",
    }
    payload = {
        "model": OR_MODEL,
        "max_tokens": 4000,
        "temperature": 0.9,
        "messages": [
            {"role": "system", "content": BRIEF_SYSTEM},
            {"role": "user", "content": content},
        ],
        "reasoning": {"exclude": True},
    }
    r = requests.post(OR_URL, headers=headers, json=payload, timeout=180)
    r.raise_for_status()
    out = r.json()["choices"][0]["message"]["content"]
    data = _extract_json(out)
    return data.get("briefs", [])[:n_briefs]


def analyze_reel(url: str, user_note: str = "", n_briefs: int = 4) -> tuple[list[dict], list[str]]:
    """Full pipeline: download → extract frames → vision → briefs. Returns (briefs, frame_paths)."""
    if DEBUG_NO_OPENROUTER:
        stub = [{"id": str(i + 1), "title": f"Stub Brief {i+1}", "hook": f"Hook for {url}",
                 "treatment": "stub", "image_prompt": "stub", "video_prompt": "stub",
                 "camera": "static", "palette": "test"} for i in range(n_briefs)]
        return stub, []
    video_path = _download_video(url)
    frames = _extract_frames(video_path, FRAME_COUNT)
    if not frames:
        raise RuntimeError(f"No frames extracted from {video_path}")
    briefs = _vision_brief(frames, user_note, n_briefs)
    return briefs, frames


if __name__ == "__main__":
    import sys
    url = sys.argv[1] if len(sys.argv) > 1 else None
    if not url:
        print("Usage: reel_analyzer.py <reel_url> [note]")
        sys.exit(1)
    note = " ".join(sys.argv[2:])
    briefs, frames = analyze_reel(url, note, n_briefs=3)
    print(f"\nFrames: {frames}")
    for i, b in enumerate(briefs, 1):
        print(f"\n--- Brief {i}: {b.get('title')} ---")
        print(f"Hook: {b.get('hook')}")
        print(f"Treatment: {b.get('treatment')}")
