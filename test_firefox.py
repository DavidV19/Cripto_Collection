import time
import re
import shutil
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

TARGET_URL = "https://cryptoquant.com/asset/btc/stars"

FIREFOX_PROFILE_PATH = "/home/davidveloz1999/.mozilla/firefox/enapqbf5.default-release"

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()

def main():
    gecko = shutil.which("geckodriver")
    print("geckodriver:", gecko)

    service = Service(gecko)

    options = Options()
    options.profile = FIREFOX_PROFILE_PATH  # ✅ forma correcta en Selenium 4

    driver = webdriver.Firefox(service=service, options=options)
    wait = WebDriverWait(driver, 60)

    try:
        driver.get(TARGET_URL)
        time.sleep(5)

        print("browserName:", driver.capabilities.get("browserName"))
        print("URL actual:", driver.current_url)

        driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.6);")
        time.sleep(2)

        wait.until(EC.presence_of_element_located((By.XPATH, "//*[contains(., 'Funding Rates')]")))
        print("✅ Funding Rates visible.")

        metrics = [
            "Funding Rates",
            "Exchange Netflow (Total)",
            "Taker Buy Sell Ratio",
            "Open Interest"
        ]

        captured_at = datetime.now().isoformat(timespec="seconds")

        for m in metrics:
            try:
                tr = driver.find_element(By.XPATH, f"//table//tbody//tr[.//*[contains(., '{m}')]]")
                tds = tr.find_elements(By.TAG_NAME, "td")
                cells = [clean(td.text) for td in tds]

                print(f"[{captured_at}] {cells[0]} | Last: {cells[2]} | 24H: {cells[3]}")
            except Exception as e:
                print("No encontrado:", m, "|", e)

        time.sleep(10)

    finally:
        driver.quit()

if __name__ == "__main__":
    main()