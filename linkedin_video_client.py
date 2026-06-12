"""
LinkedIn video posting client.

Flow:
  1. Register upload (get upload URL + asset URN)
  2. Upload the video binary via PUT
  3. Create a UGC post referencing the asset URN

Auth: Bearer token via LINKEDIN_ACCESS_TOKEN env var
"""
import os
import requests

BASE = "https://api.linkedin.com/v2"


def _token() -> str:
    t = os.getenv("LINKEDIN_ACCESS_TOKEN", "")
    if not t:
        raise RuntimeError("LINKEDIN_ACCESS_TOKEN not set. Run: python linkedin_auth.py")
    return t


def _urn() -> str:
    u = os.getenv("LINKEDIN_PERSON_URN", "")
    if not u:
        raise RuntimeError("LINKEDIN_PERSON_URN not set. Run: python linkedin_auth.py")
    return u


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }


def post_video(video_path: str, caption: str) -> str:
    """
    Upload a local video file to LinkedIn and create a video post.

    Args:
        video_path: Absolute path to the local .mp4 file.
        caption:    Post text / caption.

    Returns:
        The LinkedIn post URN.
    """
    token = _token()
    person_urn = _urn()

    # Step 1: Register upload
    reg_resp = requests.post(
        f"{BASE}/assets?action=registerUpload",
        headers=_headers(token),
        json={
            "registerUploadRequest": {
                "recipes": ["urn:li:digitalmediaRecipe:feedshare-video"],
                "owner": person_urn,
                "serviceRelationships": [
                    {
                        "relationshipType": "OWNER",
                        "identifier": "urn:li:userGeneratedContent",
                    }
                ],
            }
        },
        timeout=15,
    )
    reg_resp.raise_for_status()
    reg_data = reg_resp.json()
    upload_url = reg_data["value"]["uploadMechanism"][
        "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"
    ]["uploadUrl"]
    asset_urn = reg_data["value"]["asset"]
    print(f"[LinkedIn] Registered upload, asset: {asset_urn}")

    # Step 2: Upload video binary
    with open(video_path, "rb") as f:
        put_resp = requests.put(
            upload_url,
            headers={"Authorization": f"Bearer {token}"},
            data=f,
            timeout=120,
        )
    put_resp.raise_for_status()
    print(f"[LinkedIn] Video uploaded (HTTP {put_resp.status_code})")

    # Step 3: Create post
    payload = {
        "author": person_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": caption},
                "shareMediaCategory": "VIDEO",
                "media": [
                    {
                        "status": "READY",
                        "media": asset_urn,
                        "title": {"text": caption[:100]},
                    }
                ],
            }
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
        },
    }
    post_resp = requests.post(
        f"{BASE}/ugcPosts",
        headers=_headers(token),
        json=payload,
        timeout=15,
    )
    post_resp.raise_for_status()
    post_urn = (
        post_resp.headers.get("X-RestLi-Id") or post_resp.json().get("id", "")
    )
    print(f"[LinkedIn] Video post created: {post_urn}")
    return post_urn
