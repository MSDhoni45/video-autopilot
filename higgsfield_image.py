"""
Higgsfield Image Generator — Playwright automation on higgsfield.ai/soul (Soul),
/image (general image), /nano-banana, /flux.

Selectors are heuristic and WILL need calibration. After you run discover_main.py
with a manual login, update the SELECTOR_CANDIDATES dicts below using the captured
HTML/screenshots in ui_discovery_main/.

Usage:
    from higgsfield_image import BrowserImageGenerator
    gen = BrowserImageGenerator()
    paths = gen.generate("a cinematic villa in goa at golden hour",
                         model="soul", count=4)
"""
import json
import logging
import os
import time
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright, Page

log = logging.getLogger("hf_image")

try:
    from playwright_stealth import Stealth
    _STEALTH_OK = True
except Exception as _e:
    print(f"[HF-Image] playwright-stealth import failed: {_e}")
    _STEALTH_OK = False

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, ".higgsfield_state.json")
COOKIES_FILE = os.path.join(HERE, ".higgsfield_cookies.json")
PROFILE_DIR = os.path.join(HERE, ".higgsfield_profile")  # persistent Chrome profile
IMAGES_DIR = os.path.join(HERE, "generated_images")
SCREENSHOTS_DIR = os.path.join(HERE, "screenshots")
os.makedirs(IMAGES_DIR, exist_ok=True)
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

BASE = "https://higgsfield.ai"

# Model key → URL path. Unknown keys fall back to soul.
MODEL_URLS = {
    "soul":              "/ai/image?model=soul",
    "nano-banana":                "/ai/image?model=nano-banana",          # FREE unlimited
    "nano-banana-pro-unlimited":  "/ai/image?model=nano-banana",          # alias → same free URL
    "nano-banana-pro-2":          "/ai/image?model=nano-banana-pro-2",    # paid 2 credits
    "gpt-2.0":                    "/ai/image?model=gpt-2.0",              # paid 2 credits
    "marketing-studio":  "/marketing-studio",
    "cinema-studio":     "/cinema-studio",
    # flux slugs unverified — alias to soul for now
    "flux-dev":          "/ai/image?model=soul",
    "flux-schnell":      "/ai/image?model=soul",
    "flux-pro":          "/ai/image?model=soul",
    # GPT-2.0 slug unverified — update if Higgsfield uses a different path
    # gpt-2.0 slug unverified — override via HIGGSFIELD_GPT2_PATH env var if slug differs
    "gpt-2.0":           os.getenv("HIGGSFIELD_GPT2_PATH", "/ai/image?model=soul"),
}

DEFAULT_IMAGE_MODEL = "soul"
_FALLBACK_URL = MODEL_URLS["soul"]

MAX_WAIT = 600
POLL = 5

_GENERIC_PROMPT_SELECTORS = [
    '#hf\\:tour-image-prompt',
    '[data-tour-anchor="tour-image-prompt"]',
    'div[contenteditable="true"][role="textbox"]',
    '[aria-placeholder*="Describe" i]',
    'div[contenteditable="true"]',
]

_GENERIC_GENERATE_SELECTORS = [
    '#hf\\:image-form-submit',
    '[data-tour-anchor="tour-image-generate"]',
    'button[type="submit"]:has-text("Generate")',
    'button:has-text("Generate")',
    'button[type="submit"]',
]

# Per-model overrides. Add model-specific selectors here once calibrated.
# Falls back to "default" if model key not present.
PROMPT_SELECTORS: dict[str, list[str]] = {
    "default":           _GENERIC_PROMPT_SELECTORS,
    "soul":              _GENERIC_PROMPT_SELECTORS,
    "nano-banana":                _GENERIC_PROMPT_SELECTORS,
    "nano-banana-pro-unlimited":  _GENERIC_PROMPT_SELECTORS,
    "nano-banana-pro-2":          _GENERIC_PROMPT_SELECTORS,
    "gpt-2.0":                    _GENERIC_PROMPT_SELECTORS,
    "marketing-studio":  _GENERIC_PROMPT_SELECTORS,
    "cinema-studio":     _GENERIC_PROMPT_SELECTORS,
    "gpt-2.0":           _GENERIC_PROMPT_SELECTORS,
}

GENERATE_SELECTORS: dict[str, list[str]] = {
    "default":           _GENERIC_GENERATE_SELECTORS,
    "soul":              _GENERIC_GENERATE_SELECTORS,
    "nano-banana":                _GENERIC_GENERATE_SELECTORS,
    "nano-banana-pro-unlimited":  _GENERIC_GENERATE_SELECTORS,
    "nano-banana-pro-2":          _GENERIC_GENERATE_SELECTORS,
    "gpt-2.0":                    _GENERIC_GENERATE_SELECTORS,
    "marketing-studio":  _GENERIC_GENERATE_SELECTORS,
    "cinema-studio":     _GENERIC_GENERATE_SELECTORS,
    "gpt-2.0":           _GENERIC_GENERATE_SELECTORS,
}

COUNT_SELECTORS = [
    'input[type="number"][name*="batch" i]',
    'input[type="number"][aria-label*="count" i]',
    '[data-testid*="batch-size"]',
]

# Result images appear in a newly-rendered row/grid. Match any http(s) or blob
# image that's NOT already in the gallery before clicking Generate.
RESULT_IMG_SELECTORS = [
    'img[src^="blob:"]',
    'img[src*="cdn.higgsfield"]',
    'img[src*="higgsfield"]',
    'img[src^="http"]',
]


def list_image_models() -> list[tuple[str, str]]:
    return [(k, k.replace("-", " ").title()) for k in MODEL_URLS]


class BrowserImageGenerator:
    def __init__(self, headless: bool = None):
        # Headful always — Datadome+Cloudflare reject headless fingerprint
        # even with valid cookies. Window can be minimized; gen is non-interactive.
        self.headless = False if headless is None else headless
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def _start(self) -> Page:
        self._playwright = sync_playwright().start()
        # PERSISTENT profile: cookies + session + DOM survive across runs.
        # Login ONCE via login_persistent.py — never relogin.
        profile_dir = os.path.join(HERE, ".hf_profile")
        os.makedirs(profile_dir, exist_ok=True)
        print(f"[HF-Image] persistent profile: {profile_dir}")
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            headless=self.headless,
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
        self._browser = self._context.browser  # may be None for persistent
        # Apply stealth patches → bypass Datadome headless detection
        if _STEALTH_OK:
            try:
                Stealth().apply_stealth_sync(self._context)
                print("[HF-Image] stealth applied to context")
            except Exception as e:
                print(f"[HF-Image] stealth apply err: {e}")
        self._page = self._get_active_page()
        # Trace network failures — Datadome blocks show as ERR_FAILED
        self._page.on("requestfailed",
                      lambda r: print(f"[HF-Image][netfail] {r.method} {r.url[:120]} — {r.failure}"))
        return self._page

    @staticmethod
    def _is_junk(url: str) -> bool:
        _PREFIXES = (
            "about:blank",
            "chrome://newtab/",
            "chrome://",
            "chrome-extension://",
            "edge://",
            "data:",
        )
        if any(url.startswith(p) for p in _PREFIXES):
            return True
        if "xflow" in url and "higgsfield.ai" not in url:
            return True
        return False

    def _get_active_page(self) -> Page:
        """Return a real usable page — not blank/extension/xflow pages."""
        pages = self._context.pages
        print(f"[HF-Image] _get_active_page: {len(pages)} page(s) open")
        for p in pages:
            print(f"  {p.url}")

        # Prefer a page already on higgsfield.ai
        for p in pages:
            if "higgsfield.ai" in p.url:
                print(f"[HF-Image] chose existing higgsfield page: {p.url}")
                return p

        # Next: any non-junk page
        chosen = None
        for p in pages:
            if not self._is_junk(p.url):
                chosen = p
                break

        if chosen is None:
            print("[HF-Image] all pages junk — creating new page")
            chosen = self._context.new_page()

        print(f"[HF-Image] chose page: {chosen.url}")

        # Close junk pages to avoid Playwright confusion
        for p in pages:
            if p is not chosen and self._is_junk(p.url):
                try:
                    p.close()
                    print(f"[HF-Image] closed junk page: {p.url}")
                except Exception:
                    pass

        return chosen

    def _shot(self, name: str):
        if self._page:
            p = os.path.join(SCREENSHOTS_DIR, f"img_{name}_{int(time.time())}.png")
            try:
                self._page.screenshot(path=p, full_page=True)
                print(f"[HF-Image] screenshot: {p}")
            except Exception:
                pass

    def _save_state(self):
        # Persistent context auto-saves. Legacy storage_state export kept for debug.
        if self._context:
            try:
                self._context.storage_state(path=STATE_FILE)
            except Exception:
                pass

    def _close(self):
        try:
            self._save_state()
        except Exception:
            pass
        if self._context:
            try:
                self._context.close()
            except Exception:
                pass
        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass
        if self._playwright:
            self._playwright.stop()

    def _ensure_logged_in(self, page: Page) -> bool:
        """Probe /ai/image — prompt field visible = logged in."""
        try:
            all_cookies = self._context.cookies()
            hf = [c for c in all_cookies if "higgsfield" in c.get("domain", "") or "clerk" in c.get("domain", "")]
            print(f"[HF-Image] {len(hf)} higgsfield/clerk cookies loaded")
        except Exception as e:
            print(f"[HF-Image] cookie debug err: {e}")

        try:
            page.goto(f"{BASE}/ai/image?model=soul", wait_until="commit", timeout=30000)
        except Exception as e:
            print(f"[HF-Image] goto err: {e}")
            self._shot("goto_timeout")
            try:
                page.goto(f"{BASE}/ai/image?model=soul", wait_until="commit", timeout=30000)
            except Exception as e2:
                print(f"[HF-Image] retry goto err: {e2}")
                return False
        time.sleep(3)  # JS hydration
        print(f"[HF-Image] after goto: {page.url}")

        for attempt in range(3):
            try:
                if page.locator('#hf\\:tour-image-prompt').first.is_visible(timeout=3000):
                    print("[HF-Image] prompt field visible → logged in")
                    return True
            except Exception:
                pass
            time.sleep(3)

        if "/sign-in" in page.url or "/login" in page.url:
            print("[HF-Image] session expired. Run: python higgsfield_image.py --login")
            return False
        print(f"[HF-Image] no prompt at {page.url}")
        self._shot("not_logged_in")
        return False

    def _goto_model(self, page: Page, model: str):
        """Navigate to model URL. Wait for prompt field to confirm render."""
        page = self._get_active_page()
        self._page = page

        path = MODEL_URLS.get(model, _FALLBACK_URL)
        url = f"{BASE}{path}"
        log.info("[goto] model=%s target_url=%s", model, url)
        try:
            # "commit" fires on first byte — won't hang on slow/redirecting loads.
            page.goto(url, wait_until="commit", timeout=30000)
            log.info("[goto] goto returned, page.url=%s", page.url)
        except Exception as e:
            self._shot(f"goto_fail_{model}")
            log.warning("[goto] goto failed for model=%s url=%s err=%s — falling back to soul page", model, url, str(e)[:120])
            fallback_url = f"{BASE}{_FALLBACK_URL}"
            try:
                page.goto(fallback_url, wait_until="commit", timeout=30000)
                log.info("[goto] fallback goto returned, page.url=%s", page.url)
            except Exception as e2:
                self._shot(f"goto_fallback_fail_{model}")
                raise RuntimeError(f"[HF-Image] goto failed for model={model} AND fallback: {e2}") from e2
        time.sleep(3)  # JS hydration

        final_url = page.url
        log.info("[goto] final_url=%s (model=%s)", final_url, model)
        if not final_url or self._is_junk(final_url):
            self._shot(f"junk_after_goto_{model}")
            raise RuntimeError(
                f"[HF-Image] page stuck on junk URL after goto for model={model}: {final_url!r}"
            )

        selectors = PROMPT_SELECTORS.get(model, PROMPT_SELECTORS["default"])
        deadline = time.time() + 30
        ready = False
        matched_sel = None
        log.info("[goto] waiting for prompt UI (model=%s selectors=%d)", model, len(selectors))
        while time.time() < deadline and not ready:
            for sel in selectors:
                try:
                    if page.locator(sel).first.is_visible(timeout=1000):
                        ready = True
                        matched_sel = sel
                        break
                except Exception:
                    continue
            if not ready:
                time.sleep(1)
        if not ready:
            self._shot(f"no_prompt_ui_{model}")
            raise RuntimeError(
                f"[HF-Image] prompt UI did not appear within 30s for model={model} at {page.url}"
            )
        log.info("[goto] prompt UI ready via selector=%s", matched_sel)

    def _fill_prompt(self, page: Page, prompt: str, model: str = DEFAULT_IMAGE_MODEL) -> bool:
        """Lexical editor: focus via JS (skip actionability intercept), clear, type."""
        try:
            page.keyboard.press("Escape")
            time.sleep(0.3)
        except Exception:
            pass
        selectors = PROMPT_SELECTORS.get(model, PROMPT_SELECTORS["default"])
        for sel in selectors:
            try:
                el = page.locator(sel).first
                if not el.is_visible(timeout=2000):
                    continue
                try:
                    el.evaluate("e => e.focus()")
                except Exception:
                    el.click(force=True, timeout=3000)
                time.sleep(0.2)
                page.keyboard.press("Meta+A")
                page.keyboard.press("Delete")
                time.sleep(0.2)
                page.keyboard.type(prompt, delay=15)
                time.sleep(0.5)
                print(f"[HF-Image] prompt filled ({len(prompt)} chars) via selector: {sel}")
                return True
            except Exception as e:
                print(f"[HF-Image] prompt sel fail {sel}: {str(e)[:100]}")
                continue
        self._shot(f"prompt_not_found_{model}")
        raise RuntimeError(f"Prompt field not found for model={model}")

    def _set_count(self, page: Page, count: int):
        for sel in COUNT_SELECTORS:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.fill(str(count))
                    return True
            except Exception:
                continue
        return False

    def _click_generate(self, page: Page, model: str = DEFAULT_IMAGE_MODEL) -> bool:
        """Click Generate. Tries specific selectors only; falls back to generic button scan."""
        # Ordered most-specific → least-specific. Stop at first enabled+visible hit.
        _PREFERRED = [
            '#hf\\:image-form-submit',
            '[data-tour-anchor="tour-image-generate"]',
        ]
        _FALLBACK = [
            'button[type="submit"]:has-text("Generate")',
            'button:has-text("Generate")',
        ]

        def _try_click(el, label: str) -> bool:
            try:
                el.scroll_into_view_if_needed(timeout=2000)
                log.info("[gen-click] ready selector=%s", label)
                try:
                    el.click(timeout=3000)
                    log.info("[gen-click] clicked selector=%s", label)
                    return True
                except Exception as e1:
                    log.info("[gen-click] normal click failed (%s) — trying JS click", str(e1)[:80])
                    try:
                        el.evaluate("e => e.click()")
                        log.info("[gen-click] clicked selector=%s (JS)", label)
                        return True
                    except Exception as e2:
                        log.info("[gen-click] JS click also failed: %s", str(e2)[:80])
                        return False
            except Exception as e:
                log.info("[gen-click] scroll/inspect failed for %s: %s", label, str(e)[:80])
                return False

        for sel in _PREFERRED:
            try:
                el = page.locator(sel).first
                if el.count() > 0 and el.is_visible(timeout=2000) and el.is_enabled():
                    if _try_click(el, sel):
                        return True
            except Exception:
                continue

        # Fallback: generic text selectors
        for sel in _FALLBACK:
            try:
                el = page.locator(sel).first
                if el.count() > 0 and el.is_visible(timeout=2000) and el.is_enabled():
                    if _try_click(el, sel):
                        return True
            except Exception:
                continue

        # One retry after hydration wait
        log.info("[gen-click] button not found — waiting 3s for SPA hydration then retrying")
        time.sleep(3)
        for sel in _PREFERRED + _FALLBACK:
            try:
                el = page.locator(sel).first
                if el.count() > 0 and el.is_visible(timeout=2000) and el.is_enabled():
                    if _try_click(el, f"retry:{sel}"):
                        return True
            except Exception:
                continue

        self._shot(f"generate_not_found_{model}")
        raise RuntimeError(f"Generate button not found for model={model}")

    def _snapshot_imgs(self, page: Page) -> set:
        """Return current set of image src URLs on the page."""
        urls: set = set()
        try:
            srcs = page.evaluate(
                "Array.from(document.querySelectorAll('img')).map(i => i.src).filter(Boolean)"
            )
            for s in srcs:
                if s and ("blob:" in s or s.startswith("http")):
                    urls.add(s)
        except Exception:
            pass
        return urls

    def _collect_images(self, page: Page, expect_count: int, baseline: set, timeout: int = MAX_WAIT) -> list[str]:
        """Wait for N NEW result images (not in baseline), return their URLs."""
        print(f"[HF-Image] waiting for {expect_count} new image(s), max {timeout}s (baseline={len(baseline)})")
        deadline = time.time() + timeout
        found: list = []
        seen: set = set()
        t0 = time.time()
        last_gen_count = -1

        while time.time() < deadline and len(found) < expect_count:
            time.sleep(POLL)
            elapsed = int(time.time() - t0)
            current = self._snapshot_imgs(page)
            new = current - baseline - seen
            added = 0
            for src in new:
                # Filter obvious non-result assets (icons/logos/svg)
                if "/icon" in src or "/logo" in src or ".svg" in src:
                    continue
                seen.add(src)
                found.append(src)
                added += 1
                print(f"[HF-Image] new img #{len(found)} @ {elapsed}s: {src[:80]}...")
                if len(found) >= expect_count:
                    break

            # Per-poll heartbeat
            try:
                gen_count = page.locator('text="Generating"').count()
                if gen_count != last_gen_count:
                    last_gen_count = gen_count
                log.info("[collect] %ds elapsed | new_this_poll=%d | total_found=%d | still_generating=%d",
                         elapsed, added, len(found), gen_count)
            except Exception:
                log.info("[collect] %ds elapsed | new_this_poll=%d | total_found=%d", elapsed, added, len(found))

        if not found:
            self._shot("no_images_timeout")
            raise RuntimeError(
                f"No new images appeared within {timeout}s after Generate click. "
                f"baseline had {len(baseline)} imgs. Check screenshots/img_no_images_timeout_*.png"
            )
        return found

    def _download(self, page: Page, url: str) -> str:
        fname = f"img_{uuid.uuid4().hex[:8]}.png"
        fpath = os.path.join(IMAGES_DIR, fname)
        if url.startswith("blob:"):
            try:
                data = page.evaluate("""
                    async (u) => {
                        const r = await fetch(u);
                        const b = await r.blob();
                        return await new Promise(res => {
                            const fr = new FileReader();
                            fr.onload = () => res(fr.result);
                            fr.readAsDataURL(b);
                        });
                    }
                """, url)
                if data and "," in data:
                    import base64
                    _, b64 = data.split(",", 1)
                    with open(fpath, "wb") as f:
                        f.write(base64.b64decode(b64))
                    return fpath
            except Exception as e:
                print(f"[HF-Image] blob dl err: {e}")
                raise
        else:
            import requests
            r = requests.get(url, stream=True, timeout=60)
            r.raise_for_status()
            with open(fpath, "wb") as f:
                for chunk in r.iter_content(8192):
                    f.write(chunk)
            return fpath

    def generate(self, prompt: str, model: str = DEFAULT_IMAGE_MODEL, count: int = 4) -> list[str]:
        """Full flow. Returns list of local image paths."""
        log.info(f"[generate] start model={model} count={count} prompt={prompt[:80]}")
        # nano-banana fails slow with the default 600s cap — use 120s so errors surface fast
        collect_timeout = 120 if model in ("nano-banana", "nano-banana-pro-unlimited", "nano-banana-pro-2", "gpt-2.0") else MAX_WAIT
        try:
            log.info("[generate] launching browser")
            page = self._start()
            log.info("[generate] checking login state")
            if not self._ensure_logged_in(page):
                raise RuntimeError("Higgsfield login required. Run: python higgsfield_image.py --login")

            log.info(f"[generate] navigating to model page: {model}")
            self._goto_model(page, model)
            self._shot(f"after_goto_{model}")
            log.info(f"[generate] at URL: {page.url} | title: {page.title()!r}")

            log.info("[generate] filling prompt")
            self._fill_prompt(page, prompt, model)   # raises on failure
            self._shot(f"after_fill_{model}")
            log.info("[generate] prompt filled ok")

            self._set_count(page, count)
            self._shot(f"after_count_{model}")

            baseline = self._snapshot_imgs(page)
            log.info(f"[generate] baseline: {len(baseline)} img(s) on page before Generate")

            log.info("[generate] clicking Generate button")
            self._click_generate(page, model)         # raises on failure
            self._shot(f"after_click_{model}")
            log.info("[generate] Generate clicked — waiting for generation start signal")

            # Detect that generation actually started (up to 15s).
            # Check order: image-count growth first (most reliable, catches fast models
            # that finish before any loading spinner appears), then submit-disabled,
            # then narrow CSS/aria signals. [class*="loading"] dropped — too broad,
            # matches unrelated nav/UI spinners and causes false positives.
            _START_SIGNALS = [
                'text="Generating"',
                '[class*="generating" i]',
                '[class*="spinner" i]',
                '[aria-busy="true"]',
                '[data-state="loading"]',
                '[role="progressbar"]',
            ]

            def _check_gen_started(tick: int) -> str | None:
                """Return signal description if generation started, else None."""
                # 1. New images appeared (fast models finish before any spinner)
                try:
                    current = self._snapshot_imgs(page)
                    if len(current) > len(baseline):
                        return f"new-img-appeared ({len(current)} > {len(baseline)} baseline)"
                except Exception:
                    pass
                # 2. Narrow CSS/aria signals (check before submit-disabled to avoid false positives)
                for sig in _START_SIGNALS:
                    try:
                        if page.locator(sig).count() > 0:
                            return f"selector:{sig}"
                    except Exception:
                        pass
                # 3. Submit button disabled (only after other checks — form-validation also disables it)
                try:
                    disabled = page.evaluate(
                        "!!document.querySelector('#hf\\\\:image-form-submit[disabled],"
                        " #hf\\\\:image-form-submit[aria-disabled=\"true\"],"
                        " [data-tour-anchor=\"tour-image-generate\"][disabled]')"
                    )
                    if disabled:
                        return "specific-submit-disabled"
                except Exception:
                    pass
                return None

            # Tick -1: check immediately (catches fast models)
            signal = _check_gen_started(-1)
            for _tick in range(15):
                if signal:
                    break
                time.sleep(1)
                signal = _check_gen_started(_tick)
                if not signal:
                    log.info("[gen-click] tick %d — no start signal yet", _tick)

            if not signal:
                self._shot(f"gen_not_started_{model}_pass1")
                log.warning("[gen-click] start-NOT-confirmed after first click — retrying once")
                try:
                    self._click_generate(page, model)
                    self._shot(f"after_retry_click_{model}")
                    time.sleep(2)
                    signal = _check_gen_started(99)
                except Exception as retry_err:
                    log.warning("[gen-click] retry click failed: %s", str(retry_err)[:120])

            if signal:
                log.info("[gen-click] start-confirmed via=%s", signal)
            else:
                self._shot(f"gen_not_started_{model}")
                raise RuntimeError(
                    f"Generate was clicked (twice) but no generation-start signal appeared "
                    f"for model={model}. Check screenshots/img_after_click_{model}_*.png"
                )
            log.info("[generate] generation confirmed started, polling for result images...")

            urls = self._collect_images(page, count, baseline, timeout=collect_timeout)
            self._shot(f"after_collect_{model}")
            log.info(f"[generate] collect done: {len(urls)} URL(s) — {[u[:70] for u in urls]}")



            log.info(f"[generate] downloading {len(urls)} image(s)")
            paths = []
            for u in urls:
                try:
                    p = self._download(page, u)
                    log.info(f"[generate] downloaded: {p}")
                    paths.append(p)
                except Exception as e:
                    log.exception("[generate] download err for %s", u[:60])
            self._shot(f"done_{model}")
            log.info(f"[generate] done, {len(paths)} path(s) returned")
            return paths
        finally:
            log.info("[generate] closing browser")
            self._close()


def login_mode():
    """Headful session for one-time login. Exports storage_state to STATE_FILE."""
    pw = sync_playwright().start()
    browser = pw.chromium.launch(
        headless=False,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )
    ctx = browser.new_context(
        viewport={"width": 1440, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    if _STEALTH_OK:
        try:
            Stealth().apply_stealth_sync(ctx)
            print("[login] stealth applied")
        except Exception as e:
            print(f"[login] stealth err: {e}")
    page = ctx.new_page()
    try:
        print("[login] navigating to higgsfield.ai/image ...")
        page.goto("https://higgsfield.ai/image", wait_until="domcontentloaded", timeout=60000)
        print(f"[login] landed on {page.url}")
    except Exception as e:
        print(f"[login] goto failed: {e}")
        print("[login] → type URL manually in the browser address bar: https://higgsfield.ai/image")

    print("=" * 60)
    print("LOGIN STEPS:")
    print(" 1. If page is BLANK → click address bar, type: https://higgsfield.ai/image")
    print(" 2. Log in fully (avatar/credits visible top-right)")
    print(" 3. Come back to THIS terminal, press ENTER")
    print("=" * 60)
    try:
        input("\nPress ENTER when logged in: ")
    except EOFError:
        time.sleep(120)

    # Verify: re-check current URL + cookies
    try:
        print(f"[login] final page url: {page.url}")
        cookies = ctx.cookies()
        hf_cookies = [c for c in cookies if "higgsfield" in c.get("domain", "")]
        print(f"[login] {len(hf_cookies)} higgsfield cookie(s) saved")
        for c in hf_cookies:
            if c["name"] in ("__client_uat", "__session", "__client"):
                v = c["value"]
                v_preview = v[:20] + "..." if len(v) > 20 else v
                print(f"   {c['name']} = {v_preview}")
    except Exception as e:
        print(f"[login] verify err: {e}")

    # Export storage_state so non-persistent contexts can load session
    try:
        ctx.storage_state(path=STATE_FILE)
        print(f"[login] storage_state exported to {STATE_FILE}")
    except Exception as e:
        print(f"[login] storage_state export err: {e}")
    ctx.close()
    browser.close()
    pw.stop()
    print(f"\n✅ Session state exported to {STATE_FILE}")
    print("Next: restart bot, it loads session from state file.")


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="One-time headful login")
    ap.add_argument("--prompt", help="Image prompt")
    ap.add_argument("--model", default=DEFAULT_IMAGE_MODEL)
    ap.add_argument("--count", type=int, default=4)
    ap.add_argument("--headful", action="store_true")
    args = ap.parse_args()
    if args.login:
        login_mode()
        sys.exit(0)
    if not args.prompt:
        ap.error("--prompt required (unless --login)")
    gen = BrowserImageGenerator(headless=not args.headful)
    paths = gen.generate(args.prompt, model=args.model, count=args.count)
    print(json.dumps(paths, indent=2))
