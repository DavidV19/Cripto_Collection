import os
import requests
import pandas as pd
from datetime import datetime, timezone

OUTPUT_DIR = "./data"
os.makedirs(OUTPUT_DIR, exist_ok=True)

def get_btc_price_binance(symbol="BTCUSDT") -> float:
    url = "https://api.binance.com/api/v3/ticker/price"
    r = requests.get(url, params={"symbol": symbol}, timeout=15)
    r.raise_for_status()
    return float(r.json()["price"])

def append_to_excel(row: dict):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = os.path.join(OUTPUT_DIR, f"btc_price_{day}.xlsx")
    df = pd.DataFrame([row])

    if os.path.exists(path):
        with pd.ExcelWriter(path, engine="openpyxl", mode="a", if_sheet_exists="overlay") as writer:
            try:
                existing = pd.read_excel(path, sheet_name="captures")
                startrow = len(existing) + 1
            except Exception:
                startrow = 0
            df.to_excel(writer, sheet_name="captures", index=False, header=(startrow == 0), startrow=startrow)
    else:
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="captures", index=False)

def main():
    ts = datetime.now(timezone.utc).isoformat()
    price = get_btc_price_binance("BTCUSDT")

    row = {"timestamp_utc": ts, "source": "binance", "symbol": "BTCUSDT", "price": price}
    append_to_excel(row)
    print(f"[OK] {ts} price={price}")

if __name__ == "__main__":
    main()