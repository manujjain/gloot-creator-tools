import re
from playwright.sync_api import Playwright, sync_playwright, expect


def run(playwright: Playwright) -> None:
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context(storage_state="tools\\order_status\\saral_session.json")
    page = context.new_page()
    page.goto("https://app.getsaral.com/dashboard/profile/6ae1d8ba6afb6822005615d6/6ae20afd6afb6822006118ca/")
    page.get_by_text("kristensolomons@gmail.comPrimary").click()
    page.get_by_text("kristensolomons@gmail.comPrimary").click()
    page.get_by_text("kristensolomons@gmail.comPrimary").click()

    # ---------------------
    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)
