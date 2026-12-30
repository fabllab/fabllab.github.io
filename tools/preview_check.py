#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local layout check: serves docs/ and measures/screenshots pages with headless Chromium.

    LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu python3 tools/preview_check.py
"""
from __future__ import annotations

import functools
import http.server
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
PORT = 8899
LANGS = ["ko", "tr", "bg", "ru", "de", "ar", "th", "fa", "ky"]
OUT = Path("/workspace/browser")


def serve() -> socketserver.TCPServer:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> int:
    OUT.mkdir(exist_ok=True)
    httpd = serve()
    base = f"http://127.0.0.1:{PORT}"
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        for code in LANGS:
            page.goto(f"{base}/{code}/", wait_until="networkidle")
            sw = page.evaluate("document.documentElement.scrollWidth")
            title = page.title()
            cards = page.evaluate("document.querySelectorAll('.post-card').length")
            chips = page.evaluate("document.querySelectorAll('.filter-chip').length")
            share_w = page.evaluate("Array.from(document.querySelectorAll('.share-bar')).map(b=>Math.round(b.getBoundingClientRect().width))")
            # filter test: pick the "guide" chip, then check hidden state changes
            page.click('.filter-chip[data-filter="guide"]')
            visible_guide = page.evaluate("Array.from(document.querySelectorAll('.post-card')).filter(c=>!c.hidden).length")
            page.click('.filter-chip[data-filter="health"]')
            visible_health = page.evaluate("Array.from(document.querySelectorAll('.post-card')).filter(c=>!c.hidden).length")
            empty_shown = page.evaluate("!document.querySelector('.filter-empty').hidden")
            page.click('.filter-chip[data-filter="all"]')
            visible_all = page.evaluate("Array.from(document.querySelectorAll('.post-card')).filter(c=>!c.hidden).length")
            print(f"{code}: scrollWidth={sw} cards={cards} chips={chips} share={share_w} | guide={visible_guide} health={visible_health}(empty={empty_shown}) all={visible_all} | {title[:60]}")
            if sw > 390:
                problems.append(f"{code} home horizontal scroll {sw}px")
            if visible_all != cards:
                problems.append(f"{code} filter 'all' shows {visible_all}/{cards}")

        # post pages
        for code in ["ko", "ar", "fa", "th", "de"]:
            page.goto(f"{base}/{code}/001-what-we-analyze/", wait_until="networkidle")
            sw = page.evaluate("document.documentElement.scrollWidth")
            panels = page.evaluate("document.querySelectorAll('.panel').length")
            tables = page.evaluate("document.querySelectorAll('.table-wrap').length")
            share_overflow = page.evaluate(
                "(() => { const b=document.querySelector('.share-actions'); return b ? Math.round(b.getBoundingClientRect().width) : -1; })()"
            )
            print(f"  post {code}: scrollWidth={sw} panels={panels} tables={tables} shareActions={share_overflow}")
            if sw > 390:
                problems.append(f"{code} post horizontal scroll {sw}px")

        # screenshots
        page.goto(f"{base}/ko/", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_ko_home.png"), full_page=True)
        page.goto(f"{base}/ar/", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_ar_home.png"), full_page=True)
        page.goto(f"{base}/ko/001-what-we-analyze/", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_ko_post.png"), full_page=True)
        page.goto(f"{base}/ar/001-what-we-analyze/", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_ar_post.png"), full_page=True)
        page.goto(f"{base}/", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_root.png"))
        page.evaluate("sessionStorage.clear()")
        page.goto(f"{base}/?stay=1", wait_until="networkidle")
        page.screenshot(path=str(OUT / "_local_chooser.png"))

        # desktop
        dctx = browser.new_context(viewport={"width": 1280, "height": 900})
        dpage = dctx.new_page()
        dpage.goto(f"{base}/ko/", wait_until="networkidle")
        dpage.screenshot(path=str(OUT / "_local_ko_home_desktop.png"), full_page=True)
        browser.close()
    httpd.shutdown()
    print("problems:", problems or "none")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
