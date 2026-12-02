import re
from playwright.sync_api import Playwright, sync_playwright, expect


def run(playwright: Playwright) -> None:
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context(storage_state="tools\\order_status\\saral_session.json")
    page = context.new_page()
    page.goto("https://app.getsaral.com/")
    page.goto("https://app.getsaral.com/dashboard")
    page.goto("https://app.getsaral.com/dashboard/profile/6ae1d8ba6afb6822005615d6/6ae20b526afb682200612368/")
    page.get_by_text("👀 Previously Shipped Products").nth(1).click()
    with page.expect_popup() as page1_info:
        page.get_by_text("Track Order").click()
    page1 = page1_info.value
    page1.get_by_text("Out for delivery").nth(1).click()
    page1.get_by_label("Close popup").click()

    # ---------------------
    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)
