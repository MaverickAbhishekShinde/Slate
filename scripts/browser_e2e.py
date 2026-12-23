from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SAMPLE_CSV = "/Users/abhishekshinde/Slate/data/samples/sports_matches.csv"
SHOTS_DIR = Path("/Users/abhishekshinde/Slate/docs/screenshots")
SHOTS_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.goto("http://localhost:3000", wait_until="networkidle")
        # Clear any prior session if present
        new_btn = page.get_by_role("button", name="New Analysis")
        if new_btn.is_visible():
            new_btn.click()
            page.wait_for_timeout(300)

        # 1. Upload sports_matches.csv
        file_input = page.locator('input[type="file"]')
        file_input.set_input_files(SAMPLE_CSV)
        page.get_by_text("Data Check: sports_matches.csv").wait_for(timeout=30000)
        page.screenshot(path=str(SHOTS_DIR / "01_data_check.png"), full_page=True)
        print("1. Data Check visible -> saved 01_data_check.png")

        # 2. Confirm & Run Automatic Analysis
        page.get_by_role("button", name="Confirm & Run Automatic Analysis").click()
        page.get_by_text("Auto-Discovery").first.wait_for(timeout=60000)
        page.wait_for_timeout(1200)  # let Vega-Lite SVGs finish rendering
        page.screenshot(path=str(SHOTS_DIR / "02_discovery.png"), full_page=True)
        discovery_count = page.locator("article").count()
        print(f"2. Discovery complete ({discovery_count} cards) -> saved 02_discovery.png")

        # 3. Ask a question
        q_input = page.get_by_placeholder("Ask a plain-language question or follow-up...")
        q_input.fill("Which team has the highest total points_scored?")
        page.get_by_role("button", name="Ask").click()
        page.get_by_text("Answer").first.wait_for(timeout=60000)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(SHOTS_DIR / "03_ask_answer.png"), full_page=True)
        after_q1_count = page.locator("article").count()
        print(f"3. Question answered ({after_q1_count} cards) -> saved 03_ask_answer.png")

        # 4. Ask a follow-up question & expand "How was this calculated?"
        q_input.fill("Compare Home vs Away average points_scored")
        page.get_by_role("button", name="Ask").click()
        page.wait_for_function(
            f"document.querySelectorAll('article').length > {after_q1_count}",
            timeout=60000,
        )
        page.wait_for_timeout(1000)
        # Expand "How was this calculated?" on the last card
        page.locator("article").last.get_by_text("How was this calculated?").click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS_DIR / "04_followup_working.png"), full_page=True)
        after_q2_count = page.locator("article").count()
        print(f"4. Follow-up answered & working expanded ({after_q2_count} cards) -> saved 04_followup_working.png")

        # 5. Reload and verify persistence
        page.reload(wait_until="networkidle")
        page.locator("article").first.wait_for(timeout=15000)
        page.wait_for_timeout(1000)
        reload_count = page.locator("article").count()
        timeline_text = page.locator("aside").nth(1).inner_text()
        assert reload_count == after_q2_count, f"Expected {after_q2_count} cards after reload, got {reload_count}"
        assert "Investigation Timeline" in timeline_text
        page.screenshot(path=str(SHOTS_DIR / "05_after_reload.png"), full_page=True)
        print(f"5. Reload persisted {reload_count} cards & timeline -> saved 05_after_reload.png")

        browser.close()


if __name__ == "__main__":
    main()
