"""
Simple login-save. Opens headful Chromium, waits for user to press ENTER
after confirming logged in, exports fresh storage_state.

No heuristics — user controls when to save.
"""
import json
import os
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, ".higgsfield_state.json")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        ctx_opts = {
            "viewport": {"width": 1440, "height": 900},
            "user_agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        if os.path.exists(STATE):
            ctx_opts["storage_state"] = STATE
            print(f"Loaded existing state from {STATE}")
        ctx = browser.new_context(**ctx_opts)
        page = ctx.new_page()
        page.goto("https://higgsfield.ai/image", wait_until="domcontentloaded", timeout=30000)
        print("\n" + "=" * 60)
        print("Browser opened at https://higgsfield.ai/image")
        print("STEPS:")
        print("  1. Log in fully (avatar visible top-right, NOT 'Login' button)")
        print("  2. Come back to this terminal")
        print("  3. Press ENTER to save state")
        print("=" * 60)
        try:
            input("\n⏸  Press ENTER once logged in: ")
        except EOFError:
            # If run detached, wait 120s
            print("No stdin — waiting 120s before saving")
            time.sleep(120)

        ctx.storage_state(path=STATE)
        print(f"✅ Saved fresh storage_state to {STATE}")

        # Verify
        d = json.load(open(STATE))
        for c in d.get("cookies", []):
            if c.get("name") == "__client_uat":
                print(f"   __client_uat = {c.get('value')!r}  (should be a timestamp, NOT '0')")
                break

        browser.close()


if __name__ == "__main__":
    main()
