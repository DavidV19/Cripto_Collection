from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time

# ==========================
# CONFIGURACIÓN DEL NAVEGADOR
# ==========================

options = Options()
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
options.add_argument("--start-maximized")

# ⚠ Si usas Chromium en Fedora, descomenta:
# options.binary_location = "/usr/bin/chromium"

# ⚠ Si usas Google Chrome, descomenta:
# options.binary_location = "/usr/bin/google-chrome"

driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()),
    options=options
)

wait = WebDriverWait(driver, 60)

# ==========================
# LOGIN MANUAL
# ==========================

driver.get("https://cryptoquant.com/login")

print("👉 Inicia sesión manualmente en el navegador.")
print("👉 NO cierres la ventana.")
input("👉 Cuando ya estés dentro de tu cuenta, presiona ENTER aquí...")

# Asegurar foco en ventana correcta
driver.switch_to.window(driver.window_handles[-1])

print("Ventanas abiertas:", driver.window_handles)
print("URL después del login:", driver.current_url)

# ==========================
# IR A LA PÁGINA OBJETIVO
# ==========================

driver.get("https://cryptoquant.com/asset/btc/stars")

print("Esperando que cargue contenido dinámico...")
time.sleep(8)

print("URL actual:", driver.current_url)

# ==========================
# INTENTO 1: EXTRAER TEXTO VISIBLE
# ==========================

elements = driver.find_elements(By.XPATH, "//*[string-length(text()) > 0]")

print(f"\nSe encontraron {len(elements)} elementos con texto.\n")

contador = 0
for el in elements:
    texto = el.text.strip()
    if texto and len(texto) < 30:  # evitar bloques enormes
        print(texto)
        contador += 1
    if contador >= 20:
        break

# ==========================
# DEBUG: MOSTRAR PARTE DEL HTML
# ==========================

print("\n===== DEBUG HTML (primeros 2000 caracteres) =====\n")
print(driver.page_source[:2000])

print("\n🚀 Script terminado. Puedes inspeccionar la página manualmente.")