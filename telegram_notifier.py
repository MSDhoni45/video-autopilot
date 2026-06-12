"""
Telegram notifications and human-in-the-loop approval for video posts.

Sends the generated video prompt + captions to a Telegram chat.
Waits for the user to reply: approve / regenerate / skip

Requires: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env
Set up a bot at https://t.me/BotFather
"""
import os
import time
import requests

BASE = "https://api.telegram.org"


def _token() -> str:
    t = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not t:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not set.")
    return t


def _chat_id() -> str:
    c = os.getenv("TELEGRAM_CHAT_ID", "")
    if not c:
        raise RuntimeError("TELEGRAM_CHAT_ID not set.")
    return c


def send(text: str) -> None:
    """Send a plain text message (fire-and-forget)."""
    try:
        requests.post(
            f"{BASE}/bot{_token()}/sendMessage",
            json={"chat_id": _chat_id(), "text": text, "parse_mode": "Markdown"},
            timeout=10,
        )
    except Exception as e:
        print(f"[Telegram] Send failed: {e}")


def request_approval(topic: str, video_prompt: str, ig_caption: str, li_caption: str) -> str:
    """
    Send the draft content to Telegram and wait for approval.

    Returns: 'approve' | 'regenerate' | 'skip'
    """
    token = _token()
    chat_id = _chat_id()

    message = (
        f"🎬 *New Video Post Draft*\n\n"
        f"*Topic:* {topic}\n\n"
        f"*Video Prompt:*\n{video_prompt}\n\n"
        f"*Instagram Caption:*\n{ig_caption}\n\n"
        f"*LinkedIn Caption:*\n{li_caption}\n\n"
        f"Reply:\n"
        f"✅ `approve` — generate & post\n"
        f"🔄 `regenerate` — re-draft content\n"
        f"⛔ `skip` — discard this topic"
    )

    # Send message
    send_resp = requests.post(
        f"{BASE}/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message, "parse_mode": "Markdown"},
        timeout=10,
    )
    send_resp.raise_for_status()
    sent_message_id = send_resp.json()["result"]["message_id"]

    # Poll for reply (up to 10 minutes)
    last_update_id = None
    deadline = time.time() + 600

    while time.time() < deadline:
        resp = requests.get(
            f"{BASE}/bot{token}/getUpdates",
            params={"timeout": 20, "allowed_updates": ["message"]},
            timeout=30,
        )
        updates = resp.json().get("result", [])
        for update in updates:
            uid = update["update_id"]
            if last_update_id is not None and uid <= last_update_id:
                continue
            last_update_id = uid

            msg = update.get("message")
            if not msg:
                continue
            if str(msg.get("chat", {}).get("id")) != str(chat_id):
                continue
            # Only accept replies after our approval request
            if msg.get("message_id", 0) <= sent_message_id:
                continue

            reply = msg.get("text", "").strip().lower()
            if reply in ("approve", "regenerate", "skip"):
                return reply
            # Mark this update as consumed
            requests.get(
                f"{BASE}/bot{token}/getUpdates",
                params={"offset": uid + 1, "limit": 1},
                timeout=10,
            )

        time.sleep(3)

    send(f"⏰ Approval timed out for topic: *{topic}*. Skipping.")
    return "skip"
