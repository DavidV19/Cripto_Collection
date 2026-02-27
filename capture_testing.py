import asyncio
import json
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Tuple, Dict

import aiohttp
import pandas as pd
import websockets

# =========================
# CONFIG
# =========================
OUTPUT_DIR = "./data"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Elige ventana: "1h", "4h", "8h", "1d"
WINDOW_NAME = "1h"
WINDOWS = {"1h": 3600, "4h": 4*3600, "8h": 8*3600, "1d": 24*3600}
WINDOW_SEC = WINDOWS[WINDOW_NAME]

# Cada cuánto guardar una fila en Excel (ej: cada 1 hora)
SNAPSHOT_EVERY_SEC = 3600  # 1 hora

# Símbolos BTC
BINANCE_SYMBOL = "BTCUSDT"
BYBIT_SYMBOL = "BTCUSDT"
OKX_INSTID = "BTC-USDT-SWAP"

# WS endpoints
BINANCE_WS = "wss://fstream.binance.com/ws/!forceOrder@arr"
BYBIT_WS = "wss://stream.bybit.com/v5/public/linear"
OKX_WS = "wss://ws.okx.com:8443/ws/v5/public"

# Precio actual BTC (gratis)
BINANCE_SPOT_PRICE_URL = f"https://api.binance.com/api/v3/ticker/price?symbol={BINANCE_SYMBOL}"

# =========================
# Estructuras rolling window
# Guardamos eventos (ts_sec, usd)
# =========================
EventDeque = Deque[Tuple[float, float]]

data: Dict[str, Dict[str, EventDeque]] = {
    "binance": {"long": deque(), "short": deque()},
    "okx": {"long": deque(), "short": deque()},
    "bybit": {"long": deque(), "short": deque()},
}

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def day_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

def to_float(x, default=0.0) -> float:
    try:
        return float(x)
    except Exception:
        return default

def prune(exchange: str, side: str, now_sec: float):
    cutoff = now_sec - WINDOW_SEC - 5
    dq = data[exchange][side]
    while dq and dq[0][0] < cutoff:
        dq.popleft()

def add_event(exchange: str, side: str, ts_sec: float, usd: float):
    dq = data[exchange][side]
    dq.append((ts_sec, usd))
    prune(exchange, side, ts_sec)

def sum_window(exchange: str, side: str, now_sec: float) -> float:
    prune(exchange, side, now_sec)
    cutoff = now_sec - WINDOW_SEC
    s = 0.0
    for ts, usd in reversed(data[exchange][side]):
        if ts < cutoff:
            break
        s += usd
    return s

async def fetch_btc_price(session: aiohttp.ClientSession) -> float:
    try:
        async with session.get(BINANCE_SPOT_PRICE_URL, timeout=aiohttp.ClientTimeout(total=10)) as r:
            j = await r.json()
            return to_float(j.get("price"), 0.0)
    except Exception:
        return 0.0

def append_to_excel(row: dict):
    path = os.path.join(OUTPUT_DIR, f"liq_totals_{WINDOW_NAME}_{day_utc()}.xlsx")
    df = pd.DataFrame([row])

    if os.path.exists(path):
        with pd.ExcelWriter(path, engine="openpyxl", mode="a", if_sheet_exists="overlay") as writer:
            try:
                existing = pd.read_excel(path, sheet_name="data")
                startrow = len(existing) + 1
            except Exception:
                startrow = 0
            df.to_excel(writer, sheet_name="data", index=False, header=(startrow == 0), startrow=startrow)
    else:
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="data", index=False)

# =========================
# WS Consumers
# =========================
async def binance_consumer():
    """
    Binance forceOrder stream
    o.S = BUY/SELL
    Interpretación típica:
      SELL => liquidación de LONG
      BUY  => liquidación de SHORT
    """
    while True:
        try:
            async with websockets.connect(BINANCE_WS, ping_interval=20, ping_timeout=20) as ws:
                print("[BINANCE] conectado")
                async for msg in ws:
                    d = json.loads(msg)
                    o = d.get("o", {})
                    sym = o.get("s") or o.get("ps") or ""
                    if sym != BINANCE_SYMBOL:
                        continue

                    side = (o.get("S") or "").upper()
                    price = to_float(o.get("p"), 0.0)
                    qty = to_float(o.get("q"), 0.0)
                    usd = price * qty

                    ts_sec = (to_float(d.get("E"), 0.0) / 1000.0) or time.time()

                    if side == "SELL":
                        add_event("binance", "long", ts_sec, usd)
                    elif side == "BUY":
                        add_event("binance", "short", ts_sec, usd)

        except Exception as e:
            print("[BINANCE] reconectando:", repr(e))
            await asyncio.sleep(3)

async def bybit_consumer():
    """
    Bybit allLiquidation.BTCUSDT
    Docs: 'Buy' => LONG liquidated, 'Sell' => SHORT liquidated
    """
    sub = {"op": "subscribe", "args": [f"allLiquidation.{BYBIT_SYMBOL}"]}

    while True:
        try:
            async with websockets.connect(BYBIT_WS, ping_interval=None) as ws:
                print("[BYBIT] conectado")
                await ws.send(json.dumps(sub))
                last_ping = time.time()

                async for msg in ws:
                    # ping
                    if time.time() - last_ping > 20:
                        try:
                            await ws.send(json.dumps({"op": "ping"}))
                        except Exception:
                            pass
                        last_ping = time.time()

                    d = json.loads(msg)
                    items = d.get("data")
                    if not isinstance(items, list):
                        continue

                    for it in items:
                        side = (it.get("S") or "").lower()  # Buy/Sell
                        price = to_float(it.get("p"), 0.0)
                        size = to_float(it.get("v"), 0.0)
                        usd = price * size
                        ts_sec = (to_float(it.get("T"), 0.0) / 1000.0) or time.time()

                        if side == "buy":
                            add_event("bybit", "long", ts_sec, usd)
                        elif side == "sell":
                            add_event("bybit", "short", ts_sec, usd)

        except Exception as e:
            print("[BYBIT] reconectando:", repr(e))
            await asyncio.sleep(3)

async def okx_consumer():
    """
    OKX liquidation-orders (SWAP)
    details.posSide: long/short
    details.bkPx: price
    details.sz: size
    """
    sub = {"op": "subscribe", "args": [{"channel": "liquidation-orders", "instType": "SWAP"}]}

    while True:
        try:
            async with websockets.connect(OKX_WS, ping_interval=20, ping_timeout=20) as ws:
                print("[OKX] conectado")
                await ws.send(json.dumps(sub))

                async for msg in ws:
                    d = json.loads(msg)
                    arr = d.get("data")
                    if not isinstance(arr, list):
                        continue

                    for block in arr:
                        if block.get("instId") != OKX_INSTID:
                            continue
                        details = block.get("details", [])
                        for it in details:
                            pos = (it.get("posSide") or "").lower()
                            price = to_float(it.get("bkPx"), 0.0)
                            sz = to_float(it.get("sz"), 0.0)
                            usd = price * sz
                            ts_sec = (to_float(it.get("ts"), 0.0) / 1000.0) or time.time()

                            if pos == "long":
                                add_event("okx", "long", ts_sec, usd)
                            elif pos == "short":
                                add_event("okx", "short", ts_sec, usd)

        except Exception as e:
            print("[OKX] reconectando:", repr(e))
            await asyncio.sleep(3)

# =========================
# Snapshot loop
# =========================
async def snapshot_loop():
    async with aiohttp.ClientSession() as session:
        # alinear a múltiplos de SNAPSHOT_EVERY_SEC
        while True:
            now = time.time()
            next_tick = ((int(now) // SNAPSHOT_EVERY_SEC) + 1) * SNAPSHOT_EVERY_SEC
            await asyncio.sleep(max(0.5, next_tick - now))

            btc_price = await fetch_btc_price(session)
            now_sec = time.time()

            row = {
                "timestamp_utc": now_iso(),
                "btc_price": btc_price,

                "Liquidaciones en long de binance": sum_window("binance", "long", now_sec),
                "Liquidaciones en short de binance": sum_window("binance", "short", now_sec),

                "Liquidaciones en long de OKX": sum_window("okx", "long", now_sec),
                "Liquidaciones en short de OKX": sum_window("okx", "short", now_sec),

                "Liquidaciones en long de Bybit": sum_window("bybit", "long", now_sec),
                "Liquidaciones en short de Bybit": sum_window("bybit", "short", now_sec),
            }

            append_to_excel(row)
            print("[SNAPSHOT]", row["timestamp_utc"], "btc=", btc_price)

async def main():
    await asyncio.gather(
        binance_consumer(),
        okx_consumer(),
        bybit_consumer(),
        snapshot_loop(),
    )

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nSaliendo…")