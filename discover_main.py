"""
Discover higgsfield.ai main site (where Creator plan credits live).
Opens browser, waits for manual login, saves full storage_state (cookies + localStorage),
captures key pages HTML + screenshots.
"""
import json
import os
import time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, ".higgsfield_state.json")
OUT_DIR = os.path.join(HERE, "ui_discovery_main")
os.makedirs(OUT_DIR, exist_ok=True)

# Key URLs to capture after login
URLS = [
    ("home",       "https://higgsfield.ai/"),
    ("create",     "https://higgsfield.ai/create"),
    ("soul",       "https://higgsfield.ai/soul"),
    ("dop",        "https://higgsfield.ai/dop"),
    ("image",      "https://higgsfield.ai/image"),
    ("video",      "https://higgsfield.ai/video"),
    ("dashboard",  "https://higgsfield.ai/dashboard"),
    ("explore",    "https://higgsfield.ai/explore"),
    ("account",    "https://higgsfield.ai/account"),
]


def capture(page, tag: str):
    ts = int(time.time())
    stem = os.path.join(OUT_DIR, f"{ts}_{tag}")
    try:
        page.screenshot(path=f"{stem}.png", full_page=True)
        with open(f"{stem}.html", "w") as f:
            f.write(page.content())
        with open(f"{stem}.meta.txt", "w") as f:
            f.write(f"URL: {page.url}\nTitle: {page.title()}\n")
        print(f"  saved: {tag}.png/html")
    except Exception as e:
        print(f"  capture err: {e}")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])

        # Use storage_state if exists
        ctx_opts = {"viewport": {"width": 1440, "height": 900}}
        if os.path.exists(STATE_FILE):
            ctx_opts["storage_state"] = STATE_FILE
            print(f"Loading existing storage_state from {STATE_FILE}")
        ctx = browser.new_context(**ctx_opts)

        page = ctx.new_page()
        page.goto("https://higgsfield.ai/", wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)

        # Check if logged in: look for login/signin text
        current = page.url
        print(f"Landed at: {current}")
        content_lower = page.content().lower()
        needs_login = "sign in" in content_lower or "log in" in content_lower or "/login" in current or "/sign-in" in current

        if needs_login:
            print("\n" + "=" * 60)
            print("⚠️  NEED MANUAL LOGIN")
            print("=" * 60)
            print("In the visible browser window:")
            print("  1. Log into higgsfield.ai with your Creator plan account")
            print("  2. Wait for dashboard to load")
            print("  3. Script will auto-detect once logged in")
            print("=" * 60 + "\n")

            # Wait up to 5 min for user to complete login
            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(4)
                page_content = page.content().lower()
                # Heuristic: logged in if no more "sign in" button visible and URL not login
                if "/sign-in" not in page.url and "/login" not in page.url:
                    # Extra check: look for any user/credit/account indicator
                    if any(k in page_content for k in ["credit", "account", "profile", "logout", "sign out"]):
                        print(f"✅ Login detected at: {page.url}")
                        break
            else:
                print("❌ Login timed out.")
                browser.close()
                return

        # Save storage_state now
        ctx.storage_state(path=STATE_FILE)
        print(f"✅ storage_state saved to {STATE_FILE}")

        # Visit & capture each URL
        for tag, url in URLS:
            print(f"\n→ {tag}: {url}")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                time.sleep(4)  # let SPA render
                print(f"  landed: {page.url}")
                capture(page, tag)
            except Exception as e:
                print(f"  ERR: {e}")
                capture(page, f"{tag}_err")

        print(f"\n✅ Done. Captures in {OUT_DIR}/")
        print("Browser stays open 60s — explore manually if needed.")
        time.sleep(60)
        browser.close()


if __name__ == "__main__":
    main()
