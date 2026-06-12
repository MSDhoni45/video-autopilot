"""
Higgsfield API client — video generation (text-to-video and image-to-video).

Docs: https://cloud.higgsfield.ai  (login to see your API reference)
Auth: Bearer token via HIGGSFIELD_API_KEY env var
"""
import logging
import os
import time
import requests

log = logging.getLogger(__name__)

BASE_URL = "https://api.higgsfield.ai"
POLL_INTERVAL = 10   # seconds between status checks
MAX_WAIT = 600       # 10-minute timeout

# Available models — (display_label, higgsfield_model_slug)
# Tweak slugs to match your Higgsfield plan/endpoints. Ordered by preference.
MODELS: dict = {
    "dop_turbo":    ("⚡ DOP Turbo (fast)",   "dop-turbo"),
    "dop":          ("🎬 DOP (quality)",     "dop"),
    "kling_2_5":    ("Kling 2.5",            "kling-2.5"),
    "kling_2_6":    ("Kling 2.6",            "kling-2.6"),
    "kling_3_0":    ("Kling 3.0",            "kling-3.0"),
    "seedance_2_0": ("Seedance 2.0",         "seedance-2.0"),
    "hailuo":       ("Hailuo (It Zero)",     "hailuo"),
    "veo_3":        ("Veo 3",                "veo-3"),
}
DEFAULT_MODEL_KEY = "dop_turbo"

# Allowed duration values (seconds) per model slug. None = no restriction.
DURATION_ALLOWED: dict = {
    "kling-2.5":    [5, 10],
    "kling-2.6":    [5, 10],
    "kling-3.0":    [5, 10],
    "seedance-2.0": [5, 10],
    "hailuo":       [6],
    "veo-3":        [8],
    "dop-turbo":    None,
    "dop":          None,
}


def _clamp_duration(model: str, requested) -> int | None:
    """Clamp requested seconds to nearest value allowed by model. Logs mapping."""
    if not requested:
        return None
    try:
        requested = int(requested)
    except (TypeError, ValueError):
        return None
    allowed = DURATION_ALLOWED.get(model)
    if not allowed:
        log.info("[duration] model=%s no restriction → %ds", model, requested)
        return requested
    nearest = min(allowed, key=lambda x: abs(x - requested))
    if nearest != requested:
        log.warning("[duration] model=%s requested=%ds → clamped to %ds (allowed=%s)", model, requested, nearest, allowed)
    else:
        log.info("[duration] model=%s duration=%ds exact", model, requested)
    return nearest


def model_choices() -> list:
    """Return (key, label) list for UI rendering."""
    return [(k, v[0]) for k, v in MODELS.items()]


def resolve_model(key: str) -> str:
    """Map UI key → API slug. Falls back to default."""
    return MODELS.get(key, MODELS[DEFAULT_MODEL_KEY])[1]


def _headers() -> dict:
    key = os.getenv("HIGGSFIELD_API_KEY", "")
    if not key:
        raise RuntimeError("HIGGSFIELD_API_KEY not set in .env")
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


# Transient HTTP codes worth retrying (gateway/proxy errors)
_RETRYABLE = {502, 503, 504, 520, 521, 522, 523, 524}
_MAX_RETRIES = 3
_RETRY_BACKOFF = 15  # seconds between retries


def _submit_video(prompt: str, image_url: str, model: str, duration: int) -> dict:
    """POST to Higgsfield text2video/image2video. Retries on transient 5xx. Returns parsed JSON."""
    payload: dict = {"prompt": prompt, "model": model}
    if image_url:
        payload["image_url"] = image_url
    clamped_dur = _clamp_duration(model, duration)
    if clamped_dur:
        payload["duration"] = clamped_dur

    endpoint = "/v1/image2video" if image_url else "/v1/text2video"
    last_err = None

    for attempt in range(1, _MAX_RETRIES + 1):
        log.info("[hf] POST %s model=%s attempt=%d/%d", endpoint, model, attempt, _MAX_RETRIES)
        try:
            resp = requests.post(
                f"{BASE_URL}{endpoint}",
                headers=_headers(),
                json=payload,
                timeout=30,
            )
        except requests.RequestException as e:
            last_err = f"network error: {e}"
            log.warning("[hf] attempt %d network err: %s", attempt, last_err)
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BACKOFF)
            continue

        ct = resp.headers.get("content-type", "")
        log.info("[hf] attempt=%d status=%d content-type=%s", attempt, resp.status_code, ct)

        if resp.status_code in (200, 201, 202):
            if "text/html" in ct or "<!DOCTYPE" in resp.text[:100]:
                last_err = f"HTML body on {resp.status_code} — API may be down"
                log.warning("[hf] attempt %d got HTML despite 2xx", attempt)
                if attempt < _MAX_RETRIES:
                    time.sleep(_RETRY_BACKOFF)
                continue
            return resp.json()

        body = resp.text
        is_html = "<!DOCTYPE" in body[:100] or "text/html" in ct
        reason = f"HTML error page — status {resp.status_code}" if is_html else body[:200]
        last_err = f"Higgsfield generate error {resp.status_code} [{model}]: {reason}"
        log.warning("[hf] attempt %d failed: %s", attempt, last_err)

        if resp.status_code in _RETRYABLE and attempt < _MAX_RETRIES:
            log.info("[hf] retryable status %d — waiting %ds", resp.status_code, _RETRY_BACKOFF)
            time.sleep(_RETRY_BACKOFF)
        else:
            break

    raise RuntimeError(last_err or "Higgsfield submit failed (unknown)")


def generate_video(prompt: str, image_url: str = None, model: str = "dop-turbo", duration: int = None,
                   fallback_model: str = "dop-turbo") -> str:
    """
    Submit a video generation job and poll until complete.
    Retries transient 5xx errors up to _MAX_RETRIES times.
    Falls back to fallback_model if primary model fails all retries.

    Returns:
        URL of the generated video file.

    Raises:
        RuntimeError on API error or timeout.
    """
    models_to_try = [model]
    if fallback_model and fallback_model != model:
        models_to_try.append(fallback_model)

    last_err = None
    for m in models_to_try:
        try:
            data = _submit_video(prompt, image_url, m, duration)
        except RuntimeError as e:
            last_err = str(e)
            log.error("[hf] model=%s all retries exhausted: %s", m, last_err)
            if m != models_to_try[-1]:
                log.info("[hf] falling back to next model")
            continue

        generation_id = data.get("generation_id") or data.get("id")
        status_url = data.get("status_url")

        if not generation_id and not status_url:
            video_url = data.get("video_url") or data.get("url")
            if video_url:
                return video_url
            last_err = f"Unexpected Higgsfield response: {data}"
            log.error("[hf] %s", last_err)
            continue

        return _poll_status(generation_id, status_url)

    raise RuntimeError(last_err or "All Higgsfield models failed")


def _poll_status(generation_id: str, status_url: str = None) -> str:
    """Poll until the video is ready. Retries transient errors up to 3 times."""
    deadline = time.time() + MAX_WAIT
    url = status_url or f"{BASE_URL}/v1/status/{generation_id}"
    consecutive_errors = 0

    log.info("[hf] polling generation_id=%s", generation_id)
    while time.time() < deadline:
        try:
            resp = requests.get(url, headers=_headers(), timeout=15)
        except requests.RequestException as e:
            consecutive_errors += 1
            log.warning("[hf] poll network error #%d: %s", consecutive_errors, e)
            if consecutive_errors >= 3:
                raise RuntimeError(f"Higgsfield poll network error after 3 attempts: {e}") from e
            time.sleep(POLL_INTERVAL)
            continue

        ct = resp.headers.get("content-type", "")

        if resp.status_code != 200:
            body = resp.text
            is_html = "<!DOCTYPE" in body[:100] or "text/html" in ct
            reason = f"HTML error page — status {resp.status_code}" if is_html else body[:200]
            if resp.status_code in _RETRYABLE:
                consecutive_errors += 1
                log.warning("[hf] poll retryable %d (attempt %d): %s", resp.status_code, consecutive_errors, reason)
                if consecutive_errors >= 3:
                    raise RuntimeError(f"Higgsfield status error {resp.status_code} after 3 retries: {reason}")
                time.sleep(POLL_INTERVAL)
                continue
            raise RuntimeError(f"Higgsfield status error {resp.status_code}: {reason}")

        if "text/html" in ct or "<!DOCTYPE" in resp.text[:100]:
            consecutive_errors += 1
            log.warning("[hf] poll got HTML on 200 (attempt %d)", consecutive_errors)
            if consecutive_errors >= 3:
                raise RuntimeError(f"Higgsfield status poll returned HTML (status {resp.status_code}) — API may be down")
            time.sleep(POLL_INTERVAL)
            continue

        consecutive_errors = 0
        data = resp.json()
        status = (data.get("status") or "").lower()

        if status in ("completed", "succeeded", "done", "finished"):
            video_url = (
                data.get("video_url")
                or data.get("url")
                or (data.get("result") or {}).get("url")
                or (data.get("results") or [{}])[0].get("url")
            )
            if not video_url:
                raise RuntimeError(f"No video URL in completed response: {data}")
            log.info("[hf] video ready: %s", video_url)
            return video_url

        if status in ("failed", "error"):
            raise RuntimeError(f"Higgsfield generation failed: {data}")

        log.info("[hf] status=%s — waiting %ds...", status, POLL_INTERVAL)
        time.sleep(POLL_INTERVAL)

    raise RuntimeError(
        f"Higgsfield generation timed out after {MAX_WAIT}s for job {generation_id}"
    )


def download_video(url: str, dest_path: str) -> str:
    """Download a video from a URL to a local file. Returns dest_path."""
    resp = requests.get(url, stream=True, timeout=60)
    resp.raise_for_status()
    with open(dest_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
    log.info("[hf] downloaded to %s", dest_path)
    return dest_path
