import os
import csv
import requests
from datetime import datetime, timezone, timedelta, date

SYMBOL = "BTCUSDT"
INTERVAL = "1d"
OUT_FILE = "btc_metrics_daily.csv"
BASE_URL = "https://fapi.binance.com"
TIMEOUT = 30

def safe_get(url, params):
    r = requests.get(url, params=params, timeout=TIMEOUT)
    if r.status_code != 200:
        try:
            print("HTTP", r.status_code, "->", r.json())
        except Exception:
            print("HTTP", r.status_code, "->", r.text[:300])
        r.raise_for_status()
    return r.json()

def ms_from_dt(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)

def day_start_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)

def day_end_utc(d: date) -> datetime:
    return day_start_utc(d) + timedelta(days=1)

def read_existing_dates():
    if not os.path.exists(OUT_FILE):
        return set()
    with open(OUT_FILE, "r", newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        return {row["date_utc"] for row in rows if row.get("date_utc")}

def read_last_oi_btc():
    if not os.path.exists(OUT_FILE):
        return None
    with open(OUT_FILE, "r", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        if not rows:
            return None
        v = rows[-1].get("open_interest_btc")
        if v in (None, "", "None"):
            return None
        try:
            return float(v)
        except Exception:
            return None

def append_row(row: dict):
    file_exists = os.path.exists(OUT_FILE)
    with open(OUT_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if not file_exists:
            w.writeheader()
        w.writerow(row)

def get_kline_for_day(d: date):
    start = ms_from_dt(day_start_utc(d))
    end = ms_from_dt(day_end_utc(d)) - 1
    url = f"{BASE_URL}/fapi/v1/klines"
    data = safe_get(url, {
        "symbol": SYMBOL,
        "interval": INTERVAL,
        "startTime": start,
        "endTime": end,
        "limit": 5
    })
    if not data:
        return None
    k = data[0]
    return {
        "open_time_ms": int(k[0]),
        "open": float(k[1]),
        "high": float(k[2]),
        "low": float(k[3]),
        "close": float(k[4]),
        "volume_base": float(k[5]),
        "taker_buy_base_vol": float(k[9]),
    }

def get_open_interest_snapshot_btc():
    url = f"{BASE_URL}/fapi/v1/openInterest"
    data = safe_get(url, {"symbol": SYMBOL})
    return float(data["openInterest"])

def get_funding_events_in_day(d):
    start = ms_from_dt(day_start_utc(d))
    end = ms_from_dt(day_end_utc(d)) - 1

    url = f"{BASE_URL}/fapi/v1/fundingRate"
    data = safe_get(url, {
        "symbol": SYMBOL,
        "startTime": start,
        "endTime": end,
        "limit": 1000
    })

    print("Funding raw events:")
    print("Funding raw:")
    for x in data:
        print(datetime.fromtimestamp(int(x["fundingTime"])/1000, tz=timezone.utc), x["fundingRate"])

    for x in data:
        print(x["fundingTime"], x["fundingRate"])

    if not data:
        return {"daily_sum": None, "daily_avg": None, "events": 0, "last_8h": None}

    vals = [float(x["fundingRate"]) for x in data]
    daily_sum = sum(vals)
    daily_avg = daily_sum / len(vals)

    print("Computed daily sum:", daily_sum)

    return {
        "daily_sum": daily_sum,
        "daily_avg": daily_avg,
        "events": len(vals),
        "last_8h": float(data[-1]["fundingRate"])
    }

def taker_buy_sell_ratio_proxy(volume_base, taker_buy_base):
    eps = 1e-12
    taker_sell = max(volume_base - taker_buy_base, eps)
    return taker_buy_base / taker_sell

def netflow_proxy(taker_ratio, funding_daily_sum, oi_change):
    if taker_ratio is None:
        taker_ratio = 1.0
    if funding_daily_sum is None:
        funding_daily_sum = 0.0
    if oi_change is None:
        oi_change = 0.0
    return (-1.0 * (taker_ratio - 1.0)) + (2.0 * funding_daily_sum) + (1e-6 * oi_change)

def main():
    today_utc = datetime.now(timezone.utc).date()
    target_day = today_utc - timedelta(days=1)  # día cerrado
    key = target_day.isoformat()

    if key in read_existing_dates():
        print(f"Ya existe {key} en {OUT_FILE}.")
        return

    k = get_kline_for_day(target_day)
    if k is None:
        print("No hay kline para el día objetivo.")
        return

    funding = get_funding_events_in_day(target_day)

    oi_btc = get_open_interest_snapshot_btc()
    last_oi = read_last_oi_btc()
    oi_change = (oi_btc - last_oi) if last_oi is not None else None

    oi_usd = oi_btc * k["close"]

    taker_ratio = taker_buy_sell_ratio_proxy(k["volume_base"], k["taker_buy_base_vol"])
    proxy = netflow_proxy(taker_ratio, funding["daily_sum"], oi_change)

    funding_daily_sum = funding["daily_sum"]
    row = {
        "date_utc": key,
        "symbol": SYMBOL,

        "open": k["open"],
        "high": k["high"],
        "low": k["low"],
        "close": k["close"],
        "volume_base": k["volume_base"],

        "taker_buy_base_vol": k["taker_buy_base_vol"],
        "taker_buy_sell_ratio_proxy": taker_ratio,

        # Funding en varias formas para comparar con CryptoQuant
        "funding_8h_last": funding["last_8h"],
        "funding_daily_sum": funding_daily_sum,
        "funding_daily_sum_pct": (funding_daily_sum * 100) if funding_daily_sum is not None else None,
        "funding_daily_avg": funding["daily_avg"],
        "funding_events": funding["events"],
        "funding_annualized": (funding_daily_sum * 365) if funding_daily_sum is not None else None,

        # OI en BTC y USD
        "open_interest_btc": oi_btc,
        "open_interest_usd": oi_usd,
        "open_interest_change_btc": oi_change,

        # Netflow proxy
        "exchange_netflow_proxy": proxy,
    }

    append_row(row)
    print("OK ->", row)

if __name__ == "__main__":
    main()
