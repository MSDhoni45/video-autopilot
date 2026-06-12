"""
Interactive login for higgsfield.ai main site.

Opens visible browser at login page. Waits for user to log in.
Detects login by checking for absence of "Login"/"Sign up" buttons in nav
AND presence of a user-specific element (avatar / credits / account menu).
Saves full storage_state (cookies + localStorage).
"""
import os
import time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, ".higgsfield_state.json")


def is_logged_in(page) -> bool:
    """Check if user is logged in (no Login button visible)."""
    try:
        # Look for visible Login / Sign up buttons in the nav
        login_btn = page.locator('a:has-text("Login"), button:has-text("Login")').first
        signup_btn = page.locator('a:has-text("Sign up"), button:has-text("Sign up")').first

        login_visible = False
        signup_visible = False
        try:
            login_visible = login_btn.is_visible(timeout=500)
        except Exception:
            pass
        try:
            signup_visible = signup_btn.is_visible(timeout=500)
        except Exception:
            pass

        if login_visible or signup_visible:
            return False

        # Additional positive signal: any user-menu / avatar / credits element
        positive_signals = [
            '[class*="avatar"]',
            '[class*="Avatar"]',
            '[aria-label*="user" i]',
            '[aria-label*="account" i]',
            'img[alt*="avatar" i]',
            'button:has-text("Logout")',
            'button:has-text("Sign out")',
            'text=/credits?/i',
        ]
        for sel in positive_signals:
            try:
                if page.locator(sel).first.is_visible(timeout=500):
                    return True
            except Exception:
                continue

        # No positive signal found but also no login button — ambiguous.
        # Return False to be safe.
        return False
    except Exception:
        return False


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

        print("\n" + "=" * 60)
        print("🔐 LOG IN TO HIGGSFIELD.AI")
        print("=" * 60)
        print("1. Browser window opened")
        print("2. Click Login (top right) and sign in with your")
        print("   Creator plan account (Google/Apple/email)")
        print("3. Wait for dashboard/home to load post-login")
        print("4. This script auto-detects + saves session")
        print("=" * 60 + "\n")

        page.goto("https://higgsfield.ai/", wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)

        deadline = time.time() + 300  # 5-min window
        check_count = 0
        while time.time() < deadline:
            time.sleep(3)
            check_count += 1
            if is_logged_in(page):
                print(f"✅ LOGIN DETECTED (check #{check_count})")
                print(f"   URL: {page.url}")
                # Extra 3s stabilization wait
                time.sleep(3)
                ctx.storage_state(path=STATE_FILE)
                print(f"✅ Saved storage_state → {STATE_FILE}")
                break
            else:
                if check_count % 10 == 0:
                    print(f"  still waiting... ({check_count} checks, URL: {page.url})")
        else:
            print("❌ Login timed out (5 min).")

        print("\nBrowser stays open 10 more seconds...")
        time.sleep(10)
        browser.close()


if __name__ == "__main__":
    main()
