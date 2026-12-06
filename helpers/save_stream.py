import logging
import json
import time
import sys
from datetime import datetime
from kiteconnect import KiteTicker
import os

# Configuration - Set these values
API_KEY = "xxx"
ACCESS_TOKEN = "xxx"
INSTRUMENTS = [256265, 260105]  # Example: NIFTY 50 (256265), RELIANCE (260105)

# File configuration
LOG_FILE = "market_data.log"
DATA_FILE = "market_data.json"  # JSON file for structured data
RECONNECT_DELAY = 5  # Seconds to wait before reconnecting
MAX_RETRIES = 100  # Maximum reconnection attempts (0 for infinite)


class MarketDataStreamer:
    def __init__(self, api_key, access_token, instruments):
        self.api_key = api_key
        self.access_token = access_token
        self.instruments = instruments
        self.kws = None
        self.retry_count = 0
        self.is_connected = False

        # Setup logging
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s - %(levelname)s - %(message)s",
            handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler(sys.stdout)],
        )
        self.logger = logging.getLogger(__name__)

        # Create data directory if it doesn't exist
        os.makedirs("data", exist_ok=True)

    def on_ticks(self, ws, ticks):
        """Callback when ticks are received"""
        timestamp = datetime.now().isoformat()

        for tick in ticks:
            try:
                # Add timestamp to tick data
                tick_data = {
                    "timestamp": timestamp,
                    "instrument_token": tick["instrument_token"],
                    "last_price": tick["last_price"],
                    "volume": tick.get("volume", 0),
                    "oi": tick.get("oi", 0),
                    "buy_quantity": tick.get("buy_quantity", 0),
                    "sell_quantity": tick.get("sell_quantity", 0),
                }

                # Log to console
                self.logger.info(
                    f"Token {tick['instrument_token']}: ₹{tick['last_price']}"
                )

                # Append to JSON file
                self.append_to_json_file(tick_data)

                # Append to log file (text format)
                self.append_to_log_file(tick_data)

            except Exception as e:
                self.logger.error(f"Error processing tick: {e}")

    def on_connect(self, ws, response):
        """Callback when connection is established"""
        self.is_connected = True
        self.retry_count = 0  # Reset retry count on successful connection
        self.logger.info("WebSocket connected")

        # Subscribe to instruments
        ws.subscribe(self.instruments)
        ws.set_mode(ws.MODE_FULL, self.instruments)
        self.logger.info(f"Subscribed to instruments: {self.instruments}")

    def on_close(self, ws, code, reason):
        """Callback when connection is closed"""
        self.is_connected = False
        self.logger.warning(f"Connection closed: {code} - {reason}")
        self.reconnect()

    def on_error(self, ws, code, reason):
        """Callback when error occurs"""
        self.logger.error(f"Error: {code} - {reason}")
        if not self.is_connected:
            self.reconnect()

    def append_to_json_file(self, data):
        """Append tick data to JSON file"""
        try:
            filepath = f"data/{DATA_FILE}"

            # Read existing data if file exists
            existing_data = []
            if os.path.exists(filepath):
                try:
                    with open(filepath, "r") as f:
                        existing_data = json.load(f)
                except json.JSONDecodeError:
                    existing_data = []

            # Append new data
            existing_data.append(data)

            # Write back to file (limit file size by keeping only last 10000 entries)
            if len(existing_data) > 10000:
                existing_data = existing_data[-5000:]

            with open(filepath, "w") as f:
                json.dump(existing_data, f, indent=2)

        except Exception as e:
            self.logger.error(f"Error writing to JSON file: {e}")

    def append_to_log_file(self, data):
        """Append tick data to text log file"""
        try:
            filepath = f"data/{LOG_FILE}"
            with open(filepath, "a") as f:
                f.write(
                    f"{data['timestamp']} - Token {data['instrument_token']}: "
                    f"Price: {data['last_price']}, Volume: {data['volume']}\n"
                )
        except Exception as e:
            self.logger.error(f"Error writing to log file: {e}")

    def reconnect(self):
        """Handle reconnection with delay"""
        if MAX_RETRIES > 0 and self.retry_count >= MAX_RETRIES:
            self.logger.error("Max retries reached. Exiting...")
            sys.exit(1)

        self.retry_count += 1
        self.logger.info(
            f"Attempting to reconnect in {RECONNECT_DELAY} seconds... (Attempt {self.retry_count})"
        )
        time.sleep(RECONNECT_DELAY)
        self.connect()

    def connect(self):
        """Establish WebSocket connection"""
        try:
            self.logger.info("Connecting to WebSocket...")
            self.kws = KiteTicker(self.api_key, self.access_token)

            # Assign callbacks
            self.kws.on_ticks = self.on_ticks
            self.kws.on_connect = self.on_connect
            self.kws.on_close = self.on_close
            self.kws.on_error = self.on_error

            # Connect
            self.kws.connect(threaded=False)

        except Exception as e:
            self.logger.error(f"Connection failed: {e}")
            self.reconnect()

    def run(self):
        """Start the market data streamer"""
        self.logger.info("Starting Market Data Streamer...")
        self.logger.info(f"Instruments: {INSTRUMENTS}")
        self.logger.info(f"Log file: {LOG_FILE}")
        self.logger.info(f"Data file: {DATA_FILE}")

        # Handle keyboard interrupt gracefully
        try:
            self.connect()
        except KeyboardInterrupt:
            self.logger.info("Stopped by user")
            if self.kws:
                self.kws.close()
            sys.exit(0)


def main():
    # Validate configuration
    if API_KEY == "your_api_key_here" or ACCESS_TOKEN == "your_access_token_here":
        print("ERROR: Please update API_KEY and ACCESS_TOKEN in the script")
        print("Get these from Zerodha Kite Console: https://console.kite.trade/")
        sys.exit(1)

    # Create and run streamer
    streamer = MarketDataStreamer(API_KEY, ACCESS_TOKEN, INSTRUMENTS)
    streamer.run()


if __name__ == "__main__":
    main()
