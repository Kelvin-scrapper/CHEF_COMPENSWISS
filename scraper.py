"""
CHEF_COMPENSWISS scraper — Compenswiss

Responsibility: DOWNLOAD ONLY.
  Uses Playwright (Chrome) to render the JS-driven annual report site and
  saves two page HTML snapshots to downloads/:
    1. performance.html   — "Overview of investment performance" table
    2. strategic.html     — "Structure of the strategic allocation" paragraph

  The site (ar.compenswiss.ch) is a Vue SPA; requests returns no table data.

Source:
  https://ar.compenswiss.ch/en_GB/investments/performance.html
  https://ar.compenswiss.ch/en_GB/investments/strategic-asset-allocation.html

Usage:
  cd CHEF_COMPENSWISS
  python -c "import scraper; print(scraper.fetch_data())"
"""

import os
from datetime import datetime


PERFORMANCE_URL = "https://ar.compenswiss.ch/en_GB/investments/performance.html"
STRATEGIC_URL   = "https://ar.compenswiss.ch/en_GB/investments/strategic-asset-allocation.html"


def _render_page(page, url: str) -> str:
    """Navigate to url, wait for content, return page text."""
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(5000)
    return page.inner_text("body")


def fetch_data(downloads_dir: str = "downloads") -> dict:
    """
    Render both compenswiss pages with Playwright and save text snapshots.
    Returns dict with keys 'performance' and 'strategic', each a file path.
    """
    from playwright.sync_api import sync_playwright

    os.makedirs(downloads_dir, exist_ok=True)
    abs_dir = os.path.abspath(downloads_dir)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    perf_path  = os.path.join(abs_dir, f"compenswiss_performance_{timestamp}.txt")
    strat_path = os.path.join(abs_dir, f"compenswiss_strategic_{timestamp}.txt")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page()
            perf_text = _render_page(page, PERFORMANCE_URL)
            with open(perf_path, "w", encoding="utf-8") as f:
                f.write(perf_text)
            print(f"[scraper] Saved performance page: {perf_path} ({len(perf_text):,} chars)")

            strat_text = _render_page(page, STRATEGIC_URL)
            with open(strat_path, "w", encoding="utf-8") as f:
                f.write(strat_text)
            print(f"[scraper] Saved strategic page: {strat_path} ({len(strat_text):,} chars)")
        finally:
            browser.close()

    return {"performance": perf_path, "strategic": strat_path}
