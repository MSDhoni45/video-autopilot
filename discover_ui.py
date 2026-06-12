"""
Diagnostic tool — opens Higgsfield in browser, captures HTML + screenshots at
every stage to help calibrate selectors.

Usage:
    python discover_ui.py
"""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

COOKIES = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".higgsfield_cookies.json")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui_discovery")
os.makedirs(OUT_DIR, exist_ok=True)

URLS = [
    "https://higgsfield.ai",
    "https://cloud.higgsfield.ai",
    "https://cloud.higgsfield.ai/generate",
    "https://cloud.higgsfield.ai/create",
    "https://cloud.higgsfield.ai/workspace",
    "https://cloud.higgsfield.ai/dashboard",
]


def capture(page, tag: str):
    """Save HTML + screenshot + URL snapshot."""
    ts = int(time.time())
    stem = os.path.join(OUT_DIR, f"{ts}_{tag}")
    try:
        page.screenshot(path=f"{stem}.png", full_page=True)
        with open(f"{stem}.html", "w") as f:
            f.write(page.content())
        with open(f"{stem}.meta.txt", "w") as f:
            f.write(f"URL: {page.url}\nTitle: {page.title()}\n")
        print(f"  saved: {stem}.png / .html")
    except Exception as e:
        print(f"  capture error: {e}")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(
            viewport={"width": 1440, "height": 900},
        )
        if os.path.exists(COOKIES):
            with open(COOKIES) as f:
                ctx.add_cookies(json.load(f))
            print(f"Loaded cookies from {COOKIES}")
        else:
            print("NO COOKIES — log in manually when browser opens")

        page = ctx.new_page()

        for url in URLS:
            tag = url.replace("https://", "").replace("/", "_").replace(".", "-")
            print(f"\n→ Visiting: {url}")
            try:
                page.goto(url, wait_until="networkidle", timeout=20000)
                time.sleep(3)
                print(f"  landed at: {page.url}")
                capture(page, tag)
            except Exception as e:
                print(f"  ERROR: {e}")
                capture(page, f"{tag}_ERROR")

        print(f"\n✅ Done. Look at {OUT_DIR}/ for screenshots + HTML.")
        print("Keeping browser open for 60s — explore manually if needed.")
        time.sleep(60)
        browser.close()


if __name__ == "__main__":
    main()
