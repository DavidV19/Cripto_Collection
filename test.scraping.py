import time
import re
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

TARGET_URL = "https://cryptoquant.com/asset/btc/stars"

# ✅ Perfil real de Firefox (tu sesión logueada)
FIREFOX_PROFILE_PATH = "/home/davidveloz1999/.mozilla/firefox/s7og7y0v.default"
METRICS = [
    "Funding Rates",
    "Exchange Netflow (Total)",
    "Taker Buy Sell Ratio",
    "Open Interest",
]

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()

def scroll_to_force_load(driver):
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.35);")
    time.sleep(1)
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.70);")
    time.sleep(1)
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.95);")
    time.sleep(2)

def main():
    # Usa tu perfil (cookies/sesión)
    profile = webdriver.FirefoxProfile(FIREFOX_PROFILE_PATH)

    options = Options()
    # options.add_argument("-headless")  # si quieres sin ventana

    driver = webdriver.Firefox(firefox_profile=profile, options=options)
    wait = WebDriverWait(driver, 60)

    try:
        driver.get(TARGET_URL)
        time.sleep(5)

        print("Navegador:", driver.capabilities.get("browserName"))
        print("URL actual:", driver.current_url)

        # Forzar lazy-load
        scroll_to_force_load(driver)

        # Esperar el bloque de la tabla (texto clave)
        wait.until(EC.presence_of_element_located((By.XPATH, "//*[contains(., 'Funding Rates')]")))
        print("✅ Funding Rates visible. Extrayendo...")

        captured_at = datetime.now().isoformat(timespec="seconds")

        for m in METRICS:
            try:
                # Busca la fila que contiene el nombre de la métrica
                tr = driver.find_element(By.XPATH, f"//table//tbody//tr[.//*[contains(., '{m}')]]")
                tds = tr.find_elements(By.TAG_NAME, "td")
                cells = [clean(td.text) for td in tds]

                # Normalmente:
                # 0 Metric | 1 Description | 2 Last Value | 3 24H (%) | 4 Last 7 Days (puede venir vacío)
                metric = cells[0] if len(cells) > 0 else m
                last_value = cells[2] if len(cells) > 2 else ""
                pct_24h = cells[3] if len(cells) > 3 else ""

                print(f"[{captured_at}] {metric} | Last: {last_value} | 24H: {pct_24h}")

            except Exception as e:
                print("⚠️ No encontrado:", m, "|", e)

        print("🚀 Fin (dejo firefox abierto 10s para que confirmes)")
        time.sleep(10)

    finally:
        driver.quit()

if __name__ == "__main__":
    main()