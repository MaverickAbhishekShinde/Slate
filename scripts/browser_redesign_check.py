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

        # Upload real file via hidden file input
        page.locator('input[type="file"]').set_input_files(SAMPLE_CSV)
        page.get_by_text("Data Check: sports_matches.csv").wait_for(timeout=30000)

        # Confirm & run automatic analysis
        page.get_by_role("button", name="Confirm & Run Automatic Analysis").click()
        page.get_by_text("Key Highlights").wait_for(timeout=60000)
        page.locator("article").first.wait_for(timeout=60000)
        page.wait_for_timeout(1500)  # let monochrome Vega-Lite SVGs finish rendering

        # Screenshot 1: Left panel OPEN (Files tab showing Metrics / Dimensions / Time)
        page.screenshot(path=str(SHOTS_DIR / "redesign_panel_open.png"), full_page=False)
        print("Saved redesign_panel_open.png")

        # Collapse left panel to icons
        page.get_by_role("button", name="Collapse sidebar").click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS_DIR / "redesign_panel_closed.png"), full_page=False)
        print("Saved redesign_panel_closed.png")

        # Expand sidebar, switch to History tab, expand "How was this calculated?" on first card
        page.get_by_role("button", name="Expand sidebar").click()
        page.wait_for_timeout(300)
        page.get_by_role("button", name="History").click()
        page.locator("article").first.get_by_text("How was this calculated?").click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS_DIR / "redesign_history_working.png"), full_page=False)
        print("Saved redesign_history_working.png")

        browser.close()


if __name__ == "__main__":
    main()
