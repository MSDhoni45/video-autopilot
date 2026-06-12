"""
Higgsfield Browser Automation — Playwright-based video generation.

Uses real browser to control cloud.higgsfield.ai:
  1. Login (cookies persisted after first manual login)
  2. Select model (Kling, Seedance, Hailuo, etc.)
  3. Enter prompt
  4. Click generate
  5. Wait for result
  6. Download video

First run: opens visible browser for manual login. Saves cookies.
Subsequent runs: headless with saved cookies.

Usage:
    from higgsfield_browser import BrowserVideoGenerator
    gen = BrowserVideoGenerator()
    video_path = gen.generate("a cinematic drone shot...", model="kling-2.5")
"""
import json
import os
import time
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext

COOKIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".higgsfield_cookies.json")
VIDEOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "generated_videos")
SCREENSHOTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
os.makedirs(VIDEOS_DIR, exist_ok=True)
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

HIGGSFIELD_URL = "https://cloud.higgsfield.ai"
LOGIN_URL = f"{HIGGSFIELD_URL}/login"
GENERATE_URL = f"{HIGGSFIELD_URL}/generate"

# Model name → UI selector text mapping (adjust if Higgsfield UI labels differ)
MODEL_MAP = {
    "dop-turbo":    "DOP Turbo",
    "dop":          "DOP",
    "kling-2.5":    "Kling 2.5",
    "kling-2.6":    "Kling 2.6",
    "kling-3.0":    "Kling 3.0",
    "seedance-2.0": "Seedance 2.0",
    "hailuo":       "Hailuo",
    "veo-3":        "Veo 3",
}

MAX_GENERATION_WAIT = 600  # 10 minutes
POLL_INTERVAL = 10


class BrowserVideoGenerator:
    """Playwright-based Higgsfield video generator."""

    def __init__(self, headless: bool = None):
        """
        Args:
            headless: Force headless mode. None = auto (headless if cookies exist).
        """
        self._has_cookies = os.path.exists(COOKIES_FILE)
        if headless is None:
            self.headless = self._has_cookies
        else:
            self.headless = headless
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def _start_browser(self) -> Page:
        """Launch browser and return page."""
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context = self._browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        # Load saved cookies if available
        if self._has_cookies:
            try:
                with open(COOKIES_FILE, "r") as f:
                    cookies = json.load(f)
                self._context.add_cookies(cookies)
                print("[HF-Browser] Loaded saved cookies.")
            except Exception as e:
                print(f"[HF-Browser] Cookie load failed: {e}")

        self._page = self._context.new_page()
        return self._page

    def _save_cookies(self):
        """Save browser cookies for next session."""
        if self._context:
            cookies = self._context.cookies()
            with open(COOKIES_FILE, "w") as f:
                json.dump(cookies, f)
            print("[HF-Browser] Cookies saved.")

    def _screenshot(self, name: str):
        """Save debug screenshot."""
        if self._page:
            path = os.path.join(SCREENSHOTS_DIR, f"{name}_{int(time.time())}.png")
            self._page.screenshot(path=path)
            print(f"[HF-Browser] Screenshot: {path}")
            return path
        return None

    def _close(self):
        """Clean up browser resources."""
        try:
            self._save_cookies()
        except Exception:
            pass
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    def _ensure_logged_in(self, page: Page) -> bool:
        """Navigate to Higgsfield and check/perform login."""
        page.goto(HIGGSFIELD_URL, wait_until="networkidle", timeout=30000)
        time.sleep(2)

        current_url = page.url
        print(f"[HF-Browser] Current URL: {current_url}")

        # Check if we're on a login/auth page
        if "login" in current_url.lower() or "auth" in current_url.lower() or "signin" in current_url.lower():
            if self.headless:
                print("[HF-Browser] Not logged in and running headless. Need manual login first.")
                print("[HF-Browser] Run: python higgsfield_browser.py --login")
                return False

            # Headful mode — wait for user to log in manually
            print("[HF-Browser] ⚠️  Please log in manually in the browser window.")
            print("[HF-Browser] Waiting up to 5 minutes for login...")
            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(3)
                current = page.url
                if "login" not in current.lower() and "auth" not in current.lower() and "signin" not in current.lower():
                    print(f"[HF-Browser] Login detected! Now at: {current}")
                    self._save_cookies()
                    return True
            print("[HF-Browser] Login timed out.")
            return False

        # Already logged in
        print("[HF-Browser] Already logged in.")
        return True

    def _navigate_to_generate(self, page: Page):
        """Navigate to the generation/create page."""
        # Try common paths
        for path in ["/generate", "/create", "/new", "/workspace"]:
            try:
                url = f"{HIGGSFIELD_URL}{path}"
                page.goto(url, wait_until="networkidle", timeout=15000)
                time.sleep(2)
                if page.url.rstrip("/") == url.rstrip("/") or "generate" in page.url or "create" in page.url:
                    print(f"[HF-Browser] At generation page: {page.url}")
                    return
            except Exception:
                continue

        # Fallback: look for create/generate button on current page
        for selector in [
            'text="Create"', 'text="Generate"', 'text="New Video"',
            'text="New"', '[data-testid*="create"]', '[data-testid*="generate"]',
            'a[href*="create"]', 'a[href*="generate"]', 'button:has-text("Create")',
        ]:
            try:
                el = page.locator(selector).first
                if el.is_visible(timeout=2000):
                    el.click()
                    page.wait_for_load_state("networkidle", timeout=10000)
                    time.sleep(2)
                    print(f"[HF-Browser] Clicked create button, now at: {page.url}")
                    return
            except Exception:
                continue

        print(f"[HF-Browser] Warning: Could not find generation page. Staying at: {page.url}")

    def _select_model(self, page: Page, model: str):
        """Select the target model in the UI."""
        label = MODEL_MAP.get(model, model)
        print(f"[HF-Browser] Selecting model: {label}")

        # Strategy 1: Click a model dropdown/selector then pick the model
        dropdown_selectors = [
            '[data-testid*="model"]', '.model-select', '.model-selector',
            'button:has-text("Model")', 'div[class*="model"]',
            '[aria-label*="model"]', 'select[name*="model"]',
        ]
        for sel in dropdown_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.click()
                    time.sleep(1)
                    break
            except Exception:
                continue

        # Strategy 2: Look for the model name as clickable text
        model_selectors = [
            f'text="{label}"',
            f'text="{label.lower()}"',
            f'div:has-text("{label}")',
            f'button:has-text("{label}")',
            f'[data-value="{model}"]',
            f'option:has-text("{label}")',
        ]
        for sel in model_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.click()
                    time.sleep(1)
                    print(f"[HF-Browser] Model selected: {label}")
                    return True
            except Exception:
                continue

        print(f"[HF-Browser] Warning: Could not find model '{label}' in UI. Using default.")
        self._screenshot("model_not_found")
        return False

    def _enter_prompt(self, page: Page, prompt: str):
        """Type the prompt into the text area."""
        prompt_selectors = [
            'textarea[placeholder*="prompt"]',
            'textarea[placeholder*="Prompt"]',
            'textarea[placeholder*="escribe"]',
            'textarea[placeholder*="describe"]',
            'textarea',
            'div[contenteditable="true"]',
            'input[type="text"][placeholder*="prompt"]',
            '[data-testid*="prompt"]',
            '.prompt-input',
        ]
        for sel in prompt_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=3000):
                    el.click()
                    el.fill("")
                    el.fill(prompt)
                    time.sleep(0.5)
                    print(f"[HF-Browser] Prompt entered ({len(prompt)} chars).")
                    return True
            except Exception:
                continue

        print("[HF-Browser] ERROR: Could not find prompt input field.")
        self._screenshot("prompt_field_not_found")
        return False

    def _click_generate(self, page: Page) -> bool:
        """Click the generate/create button."""
        gen_selectors = [
            'button:has-text("Generate")',
            'button:has-text("Create")',
            'button:has-text("Start")',
            'button:has-text("Submit")',
            'button[type="submit"]',
            '[data-testid*="generate"]',
            '[data-testid*="submit"]',
            '.generate-btn',
            'button.primary',
        ]
        for sel in gen_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=3000) and el.is_enabled():
                    el.click()
                    print("[HF-Browser] Generate clicked!")
                    return True
            except Exception:
                continue

        print("[HF-Browser] ERROR: Could not find generate button.")
        self._screenshot("generate_btn_not_found")
        return False

    def _wait_for_video(self, page: Page) -> str | None:
        """Wait for video generation to complete and return the video URL or local path."""
        print(f"[HF-Browser] Waiting for video (max {MAX_GENERATION_WAIT}s)...")
        deadline = time.time() + MAX_GENERATION_WAIT

        while time.time() < deadline:
            time.sleep(POLL_INTERVAL)
            elapsed = int(time.time() - (deadline - MAX_GENERATION_WAIT))
            print(f"[HF-Browser] Waiting... ({elapsed}s elapsed)")

            # Look for video element or download link
            video_selectors = [
                'video source', 'video[src]',
                'a[href*=".mp4"]', 'a[download*=".mp4"]',
                '[data-testid*="video"]',
                'a:has-text("Download")',
                'button:has-text("Download")',
            ]
            for sel in video_selectors:
                try:
                    el = page.locator(sel).first
                    if el.is_visible(timeout=2000):
                        # Try to get video URL
                        url = (
                            el.get_attribute("src")
                            or el.get_attribute("href")
                            or el.evaluate("el => el.closest('video')?.src")
                        )
                        if url and (".mp4" in url or "video" in url or "blob:" in url):
                            print(f"[HF-Browser] Video found: {url[:80]}...")
                            return url
                except Exception:
                    continue

            # Check for error state
            error_selectors = [
                'text="failed"', 'text="error"', 'text="Error"',
                '.error-message', '[data-testid*="error"]',
            ]
            for sel in error_selectors:
                try:
                    el = page.locator(sel).first
                    if el.is_visible(timeout=1000):
                        error_text = el.text_content()
                        print(f"[HF-Browser] Generation failed: {error_text}")
                        self._screenshot("generation_failed")
                        return None
                except Exception:
                    continue

            # Check for completion indicators
            done_selectors = [
                'text="Complete"', 'text="Done"', 'text="Ready"',
                'text="Completed"', 'text="finished"',
            ]
            for sel in done_selectors:
                try:
                    if page.locator(sel).first.is_visible(timeout=1000):
                        self._screenshot("generation_complete")
                        # Re-scan for video after done indicator
                        break
                except Exception:
                    continue

        print("[HF-Browser] Timed out waiting for video.")
        self._screenshot("generation_timeout")
        return None

    def _download_video(self, page: Page, video_url: str) -> str:
        """Download video to local file. Returns local path."""
        filename = f"video_{uuid.uuid4().hex[:8]}.mp4"
        filepath = os.path.join(VIDEOS_DIR, filename)

        if video_url.startswith("blob:"):
            # Can't download blob URLs directly — try clicking download button
            print("[HF-Browser] Blob URL detected, trying download button...")
            dl_selectors = [
                'a:has-text("Download")', 'button:has-text("Download")',
                'a[download]', '[data-testid*="download"]',
            ]
            for sel in dl_selectors:
                try:
                    with page.expect_download(timeout=30000) as dl_info:
                        page.locator(sel).first.click()
                    download = dl_info.value
                    download.save_as(filepath)
                    print(f"[HF-Browser] Downloaded via button: {filepath}")
                    return filepath
                except Exception:
                    continue

            # Fallback: extract blob via JS
            try:
                print("[HF-Browser] Extracting blob via JavaScript...")
                video_data = page.evaluate("""
                    async () => {
                        const video = document.querySelector('video');
                        if (!video || !video.src) return null;
                        const resp = await fetch(video.src);
                        const blob = await resp.blob();
                        const reader = new FileReader();
                        return new Promise(resolve => {
                            reader.onload = () => resolve(reader.result);
                            reader.readAsDataURL(blob);
                        });
                    }
                """)
                if video_data and video_data.startswith("data:"):
                    import base64
                    _, b64 = video_data.split(",", 1)
                    with open(filepath, "wb") as f:
                        f.write(base64.b64decode(b64))
                    print(f"[HF-Browser] Downloaded blob: {filepath}")
                    return filepath
            except Exception as e:
                print(f"[HF-Browser] Blob extraction failed: {e}")

            self._screenshot("download_failed")
            raise RuntimeError("Could not download blob video.")

        else:
            # Direct URL — download with requests
            import requests
            print(f"[HF-Browser] Downloading from URL...")
            resp = requests.get(video_url, stream=True, timeout=120)
            resp.raise_for_status()
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(8192):
                    f.write(chunk)
            print(f"[HF-Browser] Downloaded: {filepath}")
            return filepath

    def generate(self, prompt: str, model: str = "dop-turbo") -> str:
        """
        Full flow: login → select model → enter prompt → generate → download.

        Args:
            prompt: Video generation prompt.
            model:  Model slug (e.g. "kling-2.5", "seedance-2.0").

        Returns:
            Local file path to downloaded video.

        Raises:
            RuntimeError on failure.
        """
        try:
            page = self._start_browser()

            # Step 1: Login
            if not self._ensure_logged_in(page):
                raise RuntimeError("Higgsfield login failed. Run: python higgsfield_browser.py --login")

            # Step 2: Navigate to generation page
            self._navigate_to_generate(page)
            self._screenshot("at_generate_page")

            # Step 3: Select model
            self._select_model(page, model)

            # Step 4: Enter prompt
            if not self._enter_prompt(page, prompt):
                raise RuntimeError("Could not enter prompt in Higgsfield UI.")

            self._screenshot("before_generate")

            # Step 5: Click generate
            if not self._click_generate(page):
                raise RuntimeError("Could not click generate button in Higgsfield UI.")

            # Step 6: Wait for video
            video_url = self._wait_for_video(page)
            if not video_url:
                raise RuntimeError("Video generation failed or timed out.")

            # Step 7: Download
            video_path = self._download_video(page, video_url)
            self._screenshot("generation_complete_final")

            return video_path

        finally:
            self._close()

    def login_interactive(self):
        """Open visible browser for manual login. Saves cookies for headless use."""
        try:
            self.headless = False
            page = self._start_browser()
            page.goto(LOGIN_URL, wait_until="networkidle", timeout=30000)

            print("\n" + "=" * 60)
            print("🔐 HIGGSFIELD LOGIN")
            print("=" * 60)
            print("Log in manually in the browser window.")
            print("The browser will close automatically after login is detected.")
            print("=" * 60 + "\n")

            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(3)
                current = page.url
                if "login" not in current.lower() and "auth" not in current.lower() and "signin" not in current.lower():
                    print(f"✅ Login successful! Redirected to: {current}")
                    self._save_cookies()
                    print(f"✅ Cookies saved to {COOKIES_FILE}")
                    print("You can now run the bot in headless mode.")
                    time.sleep(2)
                    return True

            print("❌ Login timed out after 5 minutes.")
            return False
        finally:
            self._close()


# ── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Higgsfield Browser Automation")
    parser.add_argument("--login", action="store_true", help="Interactive login to save cookies")
    parser.add_argument("--prompt", type=str, help="Generate a video with this prompt")
    parser.add_argument("--model", type=str, default="dop-turbo", help="Model to use")
    parser.add_argument("--headful", action="store_true", help="Force visible browser")
    args = parser.parse_args()

    gen = BrowserVideoGenerator(headless=not args.headful if not args.login else False)

    if args.login:
        gen.login_interactive()
    elif args.prompt:
        path = gen.generate(args.prompt, model=args.model)
        print(f"\n✅ Video saved: {path}")
    else:
        print("Usage:")
        print("  python higgsfield_browser.py --login           # First time: save cookies")
        print("  python higgsfield_browser.py --prompt '...'    # Generate video")
        print("  python higgsfield_browser.py --prompt '...' --model kling-2.5 --headful")
