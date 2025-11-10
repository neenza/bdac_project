import websocket
import json
import pika
import os
import threading
import time
from datetime import datetime, timezone

# --- Configuration ---
RABBITMQ_HOST = os.environ.get("RABBITMQ_HOST", "localhost")
RABBITMQ_EXCHANGE = "market_data_exchange"
RABBITMQ_ROUTING_KEY = "ticks.crypto.btcusdt" # Topic-based routing key

BINANCE_SYMBOL = "btcusdt"
BINANCE_STREAM = f"wss://stream.binance.com:9443/ws/{BINANCE_SYMBOL}@trade"

def setup_rabbitmq():
    """Establishes connection and declares exchange."""
    try:
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(host=RABBITMQ_HOST)
        )
        channel = connection.channel()
        
        # Declare a durable topic exchange
        channel.exchange_declare(
            exchange=RABBITMQ_EXCHANGE, 
            exchange_type='topic', 
            durable=True
        )
        print(f"RabbitMQ connected and exchange '{RABBITMQ_EXCHANGE}' declared.")
        return connection, channel
    except pika.exceptions.AMQPConnectionError as e:
        print(f"Failed to connect to RabbitMQ: {e}")
        return None, None

def on_message(ws, message, rabbit_channel):
    """
    Callback for when a message is received from Binance WebSocket.
    """
    try:
        trade = json.loads(message)
        
        # --- CRITICAL: Transform Binance data to our standard format ---
        # The 'consumer.py' script expects this specific structure.
        
        # 1. Convert trade time (milliseconds) to ISO 8601 string
        trade_time_ms = int(trade['T'])
        trade_time_dt = datetime.fromtimestamp(trade_time_ms / 1000.0, tz=timezone.utc)
        
        standardized_tick = {
            "s": trade['s'],                      # Symbol
            "t": trade_time_dt.isoformat(),       # ISO Timestamp (e.g., "2025-11-03T11:45:01.123+00:00")
            "p": float(trade['p']),               # Price (as float)
            "v": float(trade['q'])                # Volume (as float)
        }
        
        # 2. Convert our standard dict to a JSON string for publishing
        message_body = json.dumps(standardized_tick)

        # 3. Publish to RabbitMQ
        rabbit_channel.basic_publish(
            exchange=RABBITMQ_EXCHANGE,
            routing_key=RABBITMQ_ROUTING_KEY,
            body=message_body,
            properties=pika.BasicProperties(
                delivery_mode=2, # Make message persistent
            )
        )
        
        print(f"Published trade: {standardized_tick['s']} @ {standardized_tick['p']}")

    except Exception as e:
        print(f"Error processing message: {e}\nMessage data: {message}")

def on_error(ws, error):
    print(f"Binance WebSocket Error: {error}")

def on_close(ws, close_status_code, close_msg):
    print("--- Disconnected from Binance WebSocket ---")
    print(f"Code: {close_status_code}, Msg: {close_msg}")

def on_open(ws):
    print("--- Connected to Binance WebSocket ---")
    # You could subscribe to more streams here if needed
    # params = {
    #     "method": "SUBSCRIBE",
    #     "params": [f"{BINANCE_SYMBOL}@trade"],
    #     "id": 1
    # }
    # ws.send(json.dumps(params))

def start_websocket(rabbit_channel):
    """Starts the WebSocket client."""
    # Pass the rabbit_channel to the on_message callback
    ws = websocket.WebSocketApp(
        BINANCE_STREAM,
        on_open=on_open,
        on_message=lambda ws, msg: on_message(ws, msg, rabbit_channel),
        on_error=on_error,
        on_close=on_close
    )
    ws.run_forever()

def main():
    while True:
        connection, channel = setup_rabbitmq()
        if channel:
            try:
                print(f"Connecting to Binance stream: {BINANCE_STREAM}")
                start_websocket(channel)
            except Exception as e:
                print(f"WebSocket connection failed: {e}")
            finally:
                if connection and not connection.is_closed:
                    connection.close()
                print("Connection closed.")
        
        print("Attempting to reconnect in 10 seconds...")
        time.sleep(10)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nShutdown requested. Exiting.")
        os._exit(0)
