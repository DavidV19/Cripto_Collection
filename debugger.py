# debug_coinglass_page.py
import os
from playwright.sync_api import sync_playwright

URL = "https://www.coinglass.com/pro/futures/LiquidationMap"
os.makedirs("debug", exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)  # IMPORTANTE: visible
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=120000)
    page.wait_for_timeout(15000)

    page.screenshot(path="debug/page.png", full_page=True)
    html = page.content()
    with open("debug/page.html", "w", encoding="utf-8") as f:
        f.write(html)

    print("Guardado: debug/page.png y debug/page.html")
    browser.close()