"""
Calibrate Higgsfield image-gen selectors.

Uses persisted browser state, navigates to each image-model URL, dumps every
candidate prompt field, button, and result <img>. Writes JSON + screenshots.

Run:
    python calibrate_selectors.py
"""
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, ".higgsfield_state.json")
OUT_DIR = os.path.join(HERE, "ui_discovery_main")
os.makedirs(OUT_DIR, exist_ok=True)

BASE = "https://higgsfield.ai"
PAGES = ["/nano-banana", "/soul", "/image"]


def _describe(el_handle):
    """Extract key attrs of an element via JS."""
    try:
        return el_handle.evaluate(
            """(el) => ({
                tag: el.tagName.toLowerCase(),
                id: el.id || null,
                name: el.getAttribute('name'),
                placeholder: el.getAttribute('placeholder'),
                aria: el.getAttribute('aria-label'),
                role: el.getAttribute('role'),
                data_testid: el.getAttribute('data-testid'),
                contenteditable: el.getAttribute('contenteditable'),
                type: el.getAttribute('type'),
                classes: (el.className && typeof el.className === 'string') ? el.className.slice(0,200) : null,
                text: (el.innerText || '').slice(0,100),
                rect: (() => { const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; })(),
                visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length),
            })"""
        )
    except Exception as e:
        return {"error": str(e)}


def probe(page, path):
    url = BASE + path
    print(f"\n=== {url} ===")
    page.goto(url, wait_until="domcontentloaded", timeout=40000)
    time.sleep(6)  # let SPA hydrate

    shot = os.path.join(OUT_DIR, f"page_{path.strip('/').replace('/','_')}.png")
    try:
        page.screenshot(path=shot, full_page=True)
    except Exception:
        pass

    # HTML dump
    html_out = os.path.join(OUT_DIR, f"page_{path.strip('/').replace('/','_')}.html")
    try:
        Path(html_out).write_text(page.content())
    except Exception:
        pass

    results = {"url": page.url, "path": path}

    # Prompt-candidates: textarea, contenteditable, input[type=text]
    selectors_to_probe = [
        ("textarea",                       "textarea"),
        ("contenteditable",                '[contenteditable="true"]'),
        ("input_text",                     'input[type="text"]'),
        ("buttons",                        "button"),
        ("data_testid_any",                "[data-testid]"),
        ("img_any",                        "img"),
    ]

    for name, sel in selectors_to_probe:
        try:
            handles = page.locator(sel).element_handles()
            desc = []
            for h in handles[:40]:
                d = _describe(h)
                if d.get("visible") is False and name != "img_any":
                    continue
                desc.append(d)
            results[name] = desc
            print(f"  {name}: {len(desc)} visible")
        except Exception as e:
            results[name] = {"error": str(e)}

    return results


def main():
    if not os.path.exists(STATE):
        print("No state file. Run discover_main.py --login first.")
        return
    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
    ctx = browser.new_context(
        storage_state=STATE,
        viewport={"width": 1440, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    page = ctx.new_page()

    all_results = {}
    for path in PAGES:
        try:
            all_results[path] = probe(page, path)
        except Exception as e:
            all_results[path] = {"error": str(e)}

    out_json = os.path.join(OUT_DIR, "calibration.json")
    Path(out_json).write_text(json.dumps(all_results, indent=2, default=str))
    print(f"\nWrote {out_json}")
    print(f"Screenshots + HTML in {OUT_DIR}/")

    ctx.storage_state(path=STATE)
    browser.close()
    pw.stop()


if __name__ == "__main__":
    main()
