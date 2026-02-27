import os
import csv
import time
import requests
from datetime import datetime, timezone

# ================= CONFIG =================
SYMBOL = "BTCUSDT"

# Binance SPOT (para taker ratio como en CryptoQuant)
SPOT_BASE_URL = "https://api.binance.com"

# Binance FUTURES (para funding/open interest como en tu script)
FUTURES_BASE_URL = "https://fapi.binance.com"

INTERVALS = ["1h", "2h", "4h", "8h", "1d"]
OUT_TEMPLATE = "btc_live_{interval}.csv"

SLEEP = 0.15
TIMEOUT = 30

# Si True: para 1d calcula funding diario = suma de eventos del día (3 ventanas de 8h).
# Si False: usa funding "as-of" (último evento antes del cierre de la vela).
USE_DAILY_FUNDING_FOR_1D = True
# ==========================================


def safe_get(url, params):
    r = requests.get(url, params=params, timeout=TIMEOUT)
    if r.status_code != 200:
        print("HTTP Error:", r.status_code, r.text)
        r.raise_for_status()
    return r.json()


def interval_to_seconds(interval: str) -> int:
    m = {"1h": 3600, "2h": 7200, "4h": 14400, "8h": 28800, "1d": 86400}
    if interval not in m:
        raise ValueError(f"Intervalo no soportado: {interval}")
    return m[interval]


# =======================
# SPOT: Klines + Taker Ratio
# =======================
def fetch_spot_klines(interval: str, limit: int):
    url = f"{SPOT_BASE_URL}/api/v3/klines"
    return safe_get(url, {"symbol": SYMBOL, "interval": interval, "limit": limit})


def parse_spot_kline(k):
    """
    Binance SPOT Kline schema:
      k[0] open time (ms)
      k[6] close time (ms)
      k[4] close price
      k[5] volume (base)
      k[9] taker buy base volume
    """
    volume_base = float(k[5])
    taker_buy_base = float(k[9])
    taker_sell_base = volume_base - taker_buy_base

    return {
        "open_time_ms": int(k[0]),
        "close_time_ms": int(k[6]),
        "close": float(k[4]),
        "volume_base": volume_base,
        "taker_buy_base": taker_buy_base,
        "taker_sell_base": taker_sell_base,
    }


def calculate_taker_buy_sell_ratio(volume_base: float, taker_buy_base: float) -> float:
    taker_sell = volume_base - taker_buy_base
    return taker_buy_base / (taker_sell + 1e-12)


def pct_change(now_val: float, prev_val: float):
    if prev_val is None or abs(prev_val) < 1e-18:
        return None
    return (now_val - prev_val) / prev_val * 100.0


def fetch_last_closed_ratio_and_24h_pct_from_spot(interval: str):
    """
    Devuelve:
      (k_now, r_now, k_prev, r_prev, pct_24h)
    Todo desde SPOT, sin usar CSV.
    """
    sec = interval_to_seconds(interval)

    if interval == "1d":
        ks = fetch_spot_klines("1d", limit=3)
        if not ks or len(ks) < 3:
            return None

        k_now = parse_spot_kline(ks[-2])   # última cerrada
        k_prev = parse_spot_kline(ks[-3])  # anterior cerrada

        r_now = calculate_taker_buy_sell_ratio(k_now["volume_base"], k_now["taker_buy_base"])
        r_prev = calculate_taker_buy_sell_ratio(k_prev["volume_base"], k_prev["taker_buy_base"])
        return k_now, r_now, k_prev, r_prev, pct_change(r_now, r_prev)

    # intradía
    n = int(86400 / sec)  # 1h->24, 2h->12, 4h->6, 8h->3
    limit = max(n + 3, 10)

    ks = fetch_spot_klines(interval, limit=limit)
    if not ks or len(ks) < (n + 2):
        return None

    k_now = parse_spot_kline(ks[-2])         # última cerrada
    k_prev = parse_spot_kline(ks[-2 - n])    # hace 24h (en velas)

    r_now = calculate_taker_buy_sell_ratio(k_now["volume_base"], k_now["taker_buy_base"])
    r_prev = calculate_taker_buy_sell_ratio(k_prev["volume_base"], k_prev["taker_buy_base"])
    return k_now, r_now, k_prev, r_prev, pct_change(r_now, r_prev)


# =======================
# FUTURES: Funding + Open Interest
# =======================
def fetch_funding_events(limit=200):
    url = f"{FUTURES_BASE_URL}/fapi/v1/fundingRate"
    return safe_get(url, {"symbol": SYMBOL, "limit": limit})


def fetch_funding_asof(asof_ms):
    asof_ms = int(asof_ms) - 1
    data = fetch_funding_events(limit=200)
    valid = [x for x in data if int(x["fundingTime"]) <= asof_ms]
    if not valid:
        return None
    last_event = max(valid, key=lambda x: int(x["fundingTime"]))
    return float(last_event["fundingRate"])


def fetch_daily_funding_sum(day_date_utc):
    events = fetch_funding_events(limit=500)
    total = 0.0
    found = 0
    for x in events:
        ft = datetime.fromtimestamp(int(x["fundingTime"]) / 1000, tz=timezone.utc)
        if ft.date() == day_date_utc:
            total += float(x["fundingRate"])
            found += 1
    return total if found > 0 else None


def fetch_open_interest():
    url = f"{FUTURES_BASE_URL}/fapi/v1/openInterest"
    data = safe_get(url, {"symbol": SYMBOL})
    return float(data["openInterest"])


# =======================
# CSV helpers
# =======================
def row_exists(csv_path, timestamp):
    if not os.path.exists(csv_path):
        return False
    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("timestamp_utc") == timestamp:
                return True
    return False


def append_row(csv_path, row):
    if not os.path.exists(csv_path):
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(row.keys()))
            writer.writeheader()
            writer.writerow(row)
        return

    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        old_fields = reader.fieldnames or []
        existing_rows = list(reader)

    new_fields = list(row.keys())
    missing = [c for c in new_fields if c not in old_fields]

    if missing:
        merged_fields = old_fields + [c for c in new_fields if c not in old_fields]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=merged_fields)
            writer.writeheader()
            for r in existing_rows:
                writer.writerow(r)
            writer.writerow(row)
        return

    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=old_fields)
        writer.writerow(row)


# =======================
# MAIN
# =======================
def main():
    for interval in INTERVALS:
        print(f"\nProcesando intervalo {interval}")

        res = fetch_last_closed_ratio_and_24h_pct_from_spot(interval)
        if not res:
            print("No se pudo obtener kline spot suficiente.")
            continue

        k_now, taker_ratio, k_prev, ratio_24h_ago, taker_ratio_24h_percent = res

        dt_close = datetime.fromtimestamp(k_now["close_time_ms"] / 1000, tz=timezone.utc)
        timestamp_iso = dt_close.isoformat()
        out_file = OUT_TEMPLATE.format(interval=interval)

        if row_exists(out_file, timestamp_iso):
            print("Ya existe registro. Saltando.")
            continue

        oi_snapshot = fetch_open_interest()

        if interval == "1d" and USE_DAILY_FUNDING_FOR_1D:
            funding = fetch_daily_funding_sum(dt_close.date())
        else:
            funding = fetch_funding_asof(k_now["close_time_ms"])

        exchange_netflow_proxy = (-1 * (taker_ratio - 1)) + (funding if funding else 0)

        # Fechas auditables del punto "actual" y "24h atrás"
        dt_prev = datetime.fromtimestamp(k_prev["close_time_ms"] / 1000, tz=timezone.utc)

        row = {
            "timestamp_utc": timestamp_iso,
            "date_utc": str(dt_close.date()),
            "day_name": dt_close.strftime("%A"),
            "time_utc": dt_close.strftime("%H:%M:%S"),
            "symbol": SYMBOL,
            "interval": interval,

            "price_close": k_now["close"],

            # --- Funding/OI (Futures) ---
            "funding_rate_decimal": funding,
            "funding_rate_percent": (funding * 100) if funding is not None else None,
            "open_interest_btc": oi_snapshot,
            "open_interest_usd": oi_snapshot * k_now["close"],

            # --- Taker ratio + 24H% (Spot) ---
            "taker_buy_sell_ratio": taker_ratio,
            "taker_buy_sell_ratio_24h_percent": taker_ratio_24h_percent,

            # --- Auditoría (para verificar el % con números base) ---
            "ratio_point_now_close_utc": dt_close.isoformat(),
            "ratio_point_24h_close_utc": dt_prev.isoformat(),

            "spot_volume_base_now": k_now["volume_base"],
            "spot_taker_buy_base_now": k_now["taker_buy_base"],
            "spot_taker_sell_base_now": k_now["taker_sell_base"],

            "spot_volume_base_24h": k_prev["volume_base"],
            "spot_taker_buy_base_24h": k_prev["taker_buy_base"],
            "spot_taker_sell_base_24h": k_prev["taker_sell_base"],

            "exchange_netflow_proxy": exchange_netflow_proxy,
        }

        append_row(out_file, row)
        print("Fila agregada correctamente.")
        print(
            "Debug:",
            "ratio_now=", taker_ratio,
            "ratio_24h_ago=", ratio_24h_ago,
            "pct_24h=", taker_ratio_24h_percent,
            "now_close=", dt_close.isoformat(),
            "prev_close=", dt_prev.isoformat()
        )
        time.sleep(SLEEP)


if __name__ == "__main__":
    main()