"""
Instagram Graph API client — publish Reels to an Instagram Business account.

Flow:
  1. Create a media container (upload metadata + video URL)
  2. Poll until the container status is FINISHED
  3. Publish the container

Docs: https://developers.facebook.com/docs/instagram-api/reference/ig-user/media
Auth: Long-lived Page Access Token with instagram_content_publish scope
"""
import os
import time
import requests

GRAPH = "https://graph.facebook.com/v20.0"
POLL_INTERVAL = 10
MAX_WAIT = 600  # 10 minutes


def _token() -> str:
    t = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
    if not t:
        raise RuntimeError("INSTAGRAM_ACCESS_TOKEN not set. See SETUP.md → Instagram.")
    return t


def _account_id() -> str:
    aid = os.getenv("INSTAGRAM_ACCOUNT_ID", "")
    if not aid:
        raise RuntimeError("INSTAGRAM_ACCOUNT_ID not set. See SETUP.md → Instagram.")
    return aid


def post_reel(video_url: str, caption: str) -> str:
    """
    Upload a video as an Instagram Reel.

    Args:
        video_url: Publicly accessible URL of the video file.
        caption:   Post caption (hashtags included).

    Returns:
        The published Instagram media ID.
    """
    account_id = _account_id()
    token = _token()

    # Step 1: Create media container
    create_url = f"{GRAPH}/{account_id}/media"
    payload = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption,
        "share_to_feed": True,
        "access_token": token,
    }
    resp = requests.post(create_url, data=payload, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(
            f"Instagram create container error {resp.status_code}: {resp.text[:400]}"
        )
    container_id = resp.json().get("id")
    if not container_id:
        raise RuntimeError(f"No container ID returned: {resp.json()}")
    print(f"[Instagram] Container created: {container_id}")

    # Step 2: Poll until container is FINISHED
    _wait_for_container(container_id, token)

    # Step 3: Publish
    publish_url = f"{GRAPH}/{account_id}/media_publish"
    pub_resp = requests.post(
        publish_url,
        data={"creation_id": container_id, "access_token": token},
        timeout=30,
    )
    if pub_resp.status_code != 200:
        raise RuntimeError(
            f"Instagram publish error {pub_resp.status_code}: {pub_resp.text[:400]}"
        )
    media_id = pub_resp.json().get("id")
    print(f"[Instagram] Published Reel: {media_id}")
    return media_id


def _wait_for_container(container_id: str, token: str) -> None:
    """Poll /{container_id}?fields=status_code until FINISHED."""
    status_url = f"{GRAPH}/{container_id}"
    deadline = time.time() + MAX_WAIT
    print(f"[Instagram] Waiting for container {container_id} to finish processing...")
    while time.time() < deadline:
        resp = requests.get(
            status_url,
            params={"fields": "status_code,status", "access_token": token},
            timeout=15,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Instagram status check error: {resp.text[:200]}")
        data = resp.json()
        status = data.get("status_code") or data.get("status", "")
        print(f"[Instagram] Container status: {status}")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container failed with status: {status}")
        time.sleep(POLL_INTERVAL)
    raise RuntimeError(f"Instagram container timed out after {MAX_WAIT}s")
