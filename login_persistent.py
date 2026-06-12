"""
One-time Higgsfield login → persistent profile.

Run ONCE:
    python3.11 ~/video-autopilot/login_persistent.py

A Chrome window opens at higgsfield.ai login.
Sign in (Google / email).
When you see /ai/image with prompt field → press ENTER here.

After that, ALL scheduled jobs reuse this profile. No relogin.
"""
import os
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, ".hf_profile")
os.makedirs(PROFILE_DIR, exist_ok=True)

print(f"[login] profile dir: {PROFILE_DIR}")
print("[login] launching Chrome (headful)...")

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=PROFILE_DIR,
        headless=False,
        viewport={"width": 1440, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://higgsfield.ai/login", wait_until="domcontentloaded", timeout=60000)
    print("\n>>> Log in manually in the Chrome window.")
    print(">>> When /ai/image opens and you can type a prompt, come back here.")
    input(">>> Press ENTER to save session and close...\n")
    print("[login] saving profile + closing")
    ctx.close()

print(f"[login] DONE — profile saved to {PROFILE_DIR}")
print("[login] Future runs reuse this. No more login.")
