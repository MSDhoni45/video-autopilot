"""
video_generator.py — prompt → image → video → URL

Flow:
  1. Generate 1 image via BrowserImageGenerator (Higgsfield/Soul).
  2. Upload image to get a public URL (or pass local path via data URI workaround).
  3. Submit image-to-video job via Higgsfield API.
  4. Poll every 10s until done.
  5. Return final video URL.

Usage:
    from video_generator import generate_video_from_prompt
    url = generate_video_from_prompt("a dramatic sunset over Mumbai skyline")
"""
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"), override=True)

from higgsfield_image import BrowserImageGenerator, DEFAULT_IMAGE_MODEL
from higgsfield_client import _headers, BASE_URL, POLL_INTERVAL, MAX_WAIT

# Configurable via .env
VIDEO_MODEL = os.getenv("VIDEO_MODEL", "kling-2.5")   # slug, not key
IMAGE_MODEL = os.getenv("IMAGE_MODEL", DEFAULT_IMAGE_MODEL)


# ---------------------------------------------------------------------------
# Image upload → public URL
# ---------------------------------------------------------------------------

def _upload_image(local_path: str) -> str:
    """
    Upload a local image to Higgsfield's asset endpoint.
    Returns a public HTTPS URL usable as image_url in image2video.

    Higgsfield upload endpoint: POST /v1/assets  (multipart/form-data)
    Response: { "url": "https://cdn.higgsfield.ai/..." }
    Falls back to direct base64 data URI if upload fails (some models accept it).
    """
    try:
        with open(local_path, "rb") as f:
            resp = requests.post(
                f"{BASE_URL}/v1/assets",
                headers={k: v for k, v in _headers().items() if k != "Content-Type"},
                files={"file": (os.path.basename(local_path), f, "image/png")},
                timeout=60,
            )
        if resp.status_code in (200, 201):
            data = resp.json()
            url = data.get("url") or data.get("asset_url") or data.get("image_url")
            if url:
                print(f"[vgen] image uploaded: {url[:80]}")
                return url
        print(f"[vgen] upload status {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        print(f"[vgen] upload error: {e}")

    # Fallback: base64 data URI (accepted by some Higgsfield endpoints)
    import base64
    with open(local_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    data_uri = f"data:image/png;base64,{b64}"
    print("[vgen] falling back to base64 data URI")
    return data_uri


# ---------------------------------------------------------------------------
# Video generation + polling
# ---------------------------------------------------------------------------

_RETRYABLE = {502, 503, 504, 520, 521, 522, 523, 524}
_MAX_RETRIES = 3
_RETRY_BACKOFF = 15


def _submit_video(image_url: str, prompt: str, model: str) -> tuple[str, str]:
    """Submit image-to-video job. Retries transient 5xx. Returns (generation_id, status_url)."""
    payload = {"prompt": prompt, "image_url": image_url, "model": model}
    last_err = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            resp = requests.post(
                f"{BASE_URL}/v1/image2video",
                headers=_headers(),
                json=payload,
                timeout=30,
            )
        except requests.RequestException as e:
            last_err = str(e)
            print(f"[vgen] submit network err attempt {attempt}: {e}")
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BACKOFF)
            continue

        if resp.status_code in (200, 201, 202):
            data = resp.json()
            if data.get("video_url") or data.get("url"):
                url = data.get("video_url") or data.get("url")
                print(f"[vgen] video URL immediate: {url}")
                return "", url
            generation_id = data.get("generation_id") or data.get("id") or ""
            status_url = data.get("status_url") or ""
            if not generation_id and not status_url:
                raise RuntimeError(f"No generation_id in response: {data}")
            print(f"[vgen] job submitted, id={generation_id}")
            return generation_id, status_url

        last_err = f"Higgsfield video submit {resp.status_code}: {resp.text[:400]}"
        print(f"[vgen] attempt {attempt} failed: {last_err[:120]}")
        if resp.status_code in _RETRYABLE and attempt < _MAX_RETRIES:
            time.sleep(_RETRY_BACKOFF)
        else:
            break

    raise RuntimeError(last_err or "Higgsfield submit failed")


def _poll_video(generation_id: str, status_url: str) -> str:
    """Poll every POLL_INTERVAL seconds until video ready. Retries transient errors."""
    url = status_url or f"{BASE_URL}/v1/status/{generation_id}"
    deadline = time.time() + MAX_WAIT
    consecutive_errors = 0
    print(f"[vgen] polling {url}")
    while time.time() < deadline:
        try:
            resp = requests.get(url, headers=_headers(), timeout=15)
        except requests.RequestException as e:
            consecutive_errors += 1
            print(f"[vgen] poll network err #{consecutive_errors}: {e}")
            if consecutive_errors >= 3:
                raise RuntimeError(f"Poll network error after 3 attempts: {e}") from e
            time.sleep(POLL_INTERVAL)
            continue

        if resp.status_code != 200:
            if resp.status_code in _RETRYABLE:
                consecutive_errors += 1
                print(f"[vgen] poll retryable {resp.status_code} (#{consecutive_errors})")
                if consecutive_errors >= 3:
                    raise RuntimeError(f"Poll {resp.status_code} after 3 retries: {resp.text[:200]}")
                time.sleep(POLL_INTERVAL)
                continue
            raise RuntimeError(f"Poll {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        consecutive_errors = 0
        status = (data.get("status") or "").lower()
        print(f"[vgen] status={status}")

        if status in ("completed", "succeeded", "done", "finished"):
            video_url = (
                data.get("video_url")
                or data.get("url")
                or (data.get("result") or {}).get("url")
                or ((data.get("results") or [{}])[0].get("url"))
            )
            if not video_url:
                raise RuntimeError(f"No video URL in completed response: {data}")
            return video_url

        if status in ("failed", "error"):
            raise RuntimeError(f"Video generation failed: {data}")

        time.sleep(POLL_INTERVAL)

    raise RuntimeError(f"Timed out after {MAX_WAIT}s for job {generation_id}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_video_from_prompt(prompt: str) -> str:
    """
    Full pipeline: prompt → image → video URL.

    Args:
        prompt: Natural language description of desired video.

    Returns:
        HTTPS URL of the generated video (MP4).

    Raises:
        RuntimeError on any step failure.
    """
    # Step 1 — generate image
    print(f"[vgen] generating image (model={IMAGE_MODEL}) ...")
    gen = BrowserImageGenerator()
    paths = gen.generate(prompt, model=IMAGE_MODEL, count=1)
    if not paths:
        raise RuntimeError("Image generation returned no paths.")
    local_image = paths[0]
    print(f"[vgen] image saved: {local_image}")

    # Step 2 — upload image → public URL
    image_url = _upload_image(local_image)

    # Step 3 — submit video job
    print(f"[vgen] submitting image-to-video (model={VIDEO_MODEL}) ...")
    generation_id, maybe_url = _submit_video(image_url, prompt, VIDEO_MODEL)

    # Immediate URL returned
    if not generation_id:
        return maybe_url

    # Step 4 — poll until done
    video_url = _poll_video(generation_id, maybe_url)
    print(f"[vgen] done: {video_url}")
    return video_url


# ---------------------------------------------------------------------------
# Re-export storyboard helpers so callers can do:
#   from video_generator import topic_to_brief, topic_to_brief_and_scenes
# ---------------------------------------------------------------------------
from scene_generator import topic_to_brief, topic_to_brief_and_scenes  # noqa: F401


# ---------------------------------------------------------------------------
# CLI smoke-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    p = " ".join(sys.argv[1:]) or "a cinematic drone shot over Mumbai at golden hour"
    print(generate_video_from_prompt(p))
