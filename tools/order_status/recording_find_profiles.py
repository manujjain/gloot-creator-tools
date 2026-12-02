import re
from playwright.sync_api import Playwright, sync_playwright, expect


def run(playwright: Playwright) -> None:
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context(storage_state="tools\\order_status\\saral_session.json")
    page = context.new_page()
    page.goto("https://app.getsaral.com/dashboard/")
    page.get_by_text("Relationships").click()
    page.get_by_role("button", name="Shipped Priority View Full").click()
    page.get_by_role("button", name="Shipped Priority View Full").click()
    with page.expect_popup() as page1_info:
        page.get_by_role("button", name="View Full Profile").click()
    page1 = page1_info.value
    page1.close()
    page.close()

    # ---------------------
    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)
