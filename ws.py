# kite_rich_live.py
import logging
import threading
import time
from kiteconnect import KiteTicker
from rich.live import Live
from rich.table import Table
import pandas as pd

logging.basicConfig(level=logging.INFO)

# Replace with your real API key and access token
API_KEY = "xxx"
ACCESS_TOKEN = "xxx"
    
df = pd.read_csv("data/nifty50kite.csv")

# Shared state between ticker callbacks and the UI thread
_latest = {}            # mapping instrument_token -> latest row dict
_lock = threading.Lock()
_stop_event = threading.Event()

# Helper: convert shared dict to a rich Table
def df_to_table(df, max_rows=50):
    table = Table(title="Live Ticks")
    cols = ["instrument_token", "trading_symbol", "last_price", "volume_traded", "change"]
    for c in cols:
        table.add_column(c, overflow="fold", justify="right" if c in ("last_price","volume_traded","change") else "left")
    for _, row in df.head(max_rows).iterrows():
        table.add_row(
            str(row.get("instrument_token","")),
            str(row.get("tradingsymbol","")),
            f"{row.get('last_price','')}",
            f"{row.get('volume_traded','')}",
            f"{row.get('change','')}"
        )
    return table

# UI thread: periodically snapshot _latest and update the live table
def live_updater(refresh_per_second=10):
    with Live(refresh_per_second=refresh_per_second) as live:
        while not _stop_event.is_set():
            with _lock:
                # create DataFrame from the latest values
                if _latest:
                    df = pd.DataFrame(list(_latest.values()))
                    # optional: sort by volume or any metric
                    if "volume_traded" in df.columns:
                        df["volume_traded"] = pd.to_numeric(df["volume_traded"], errors="coerce").fillna(0)
                        df = df.sort_values("volume_traded", ascending=False)
                else:
                    df = pd.DataFrame(columns=["instrument_token","tradingsymbol","last_price","volume_traded","change"])
            # update the table (show top N rows)
            live.update(df_to_table(df, max_rows=50))
            time.sleep(1.0 / max(1, refresh_per_second))

# Initialise KiteTicker
kws = KiteTicker(API_KEY, ACCESS_TOKEN)

def on_ticks(ws, ticks):
    """
    Called by KiteTicker when new ticks arrive.
    We update the shared _latest dict with the most recent values.
    """
    # ticks is a list of dicts; pick fields you care about
    with _lock:
        for t in ticks:
            token = t.get("instrument_token")
            # normalize fields we want to display
            mask = df['instrument_token'] == int(token)
            if mask.any():
                name = df.loc[mask, 'name'].iat[0]
            else:
                name = None

            _latest[token] = {
                "instrument_token": token,
                "tradingsymbol": name,
                "last_price": t.get("last_price", ""),
                "volume_traded": t.get("volume_traded", 0),
                "change": t.get("change", "")
            }

def on_connect(ws, response):
    subscriptions = df['instrument_token'].tolist()
    print(f"len: {len(subscriptions)}")

    ws.subscribe(subscriptions)

def on_close(ws, code, reason):
    # stop the main loop
    _stop_event.set()
    ws.stop()

# Assign callbacks
kws.on_ticks = on_ticks
kws.on_connect = on_connect
kws.on_close = on_close

if __name__ == "__main__":
    # start the live UI thread
    ui_thread = threading.Thread(target=live_updater, kwargs={"refresh_per_second": 2}, daemon=True)
    ui_thread.start()

    try:
        # this blocks; callbacks run in KiteTicker's threads
        kws.connect()
    except KeyboardInterrupt:
        # user pressed Ctrl+C
        _stop_event.set()
        kws.stop()
        ui_thread.join(timeout=2)
        print("Exiting")

