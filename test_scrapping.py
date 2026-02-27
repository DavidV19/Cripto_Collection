import requests

# Tu token de auth (cópialo de DevTools > Headers > Authorization: Bearer EYUD...)
token = 'eyJhbGciOiJIUzI1NiJ9.eyJ1c2VySWQiOiI3ODQwMTgiLCJpc3MiOiJDcnlwdG9RdWFudCIsImlhdCI6MTc3MTgwODQ3OCwiZXhwIjoxNzcxODEyMDc4fQ.WHir-kOgVRUOy8DieXXdw4q-hxjPhFc7jzNQzPTJk4E'
headers = {
    'Authorization': f'Bearer {token}',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Content-Type': 'application/json'
}

# Endpoint probable (inspecciona para confirmar, ej. /asset/btc/stars/data)
url = 'https://api.cryptoquant.com/v1/asset/btc/stars/metrics'  # ¡AJUSTA con el real!

response = requests.get(url, headers=headers)

if response.status_code == 200:
    data = response.json()
    # Ejemplo: extrae métricas (ajusta keys según JSON)
    metricas = {
        'm1': data.get('exchange_inflow_multiple', 'N/A'),  # ~0.62%
        'm2': data.get('otra_metrica', 'N/A'),              # ~2.3K
        # ... ajusta para las 4
    }
    print(metricas)
else:
    print(f"Error: {response.status_code} - Token inválido?")




