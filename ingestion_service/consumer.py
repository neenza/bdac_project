import pika
import json
import os
from pymongo import MongoClient, UpdateOne
from pymongo.errors import ConnectionFailure
from datetime import datetime, timezone

# --- Configuration ---
# Use environment variables for production
MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://mk1049739:dbpassword@cluster0.zq7xuke.mongodb.net/?appName=Cluster0")
RABBITMQ_HOST = os.environ.get("RABBITMQ_HOST", "localhost")
RABBITMQ_QUEUE = "raw_ticks_queue"
RABBITMQ_EXCHANGE = "market_data_exchange"
# Use a wildcard routing key so we capture ticks for any asset hierarchy (e.g. ticks.crypto.btcusdt)
RABBITMQ_ROUTING_KEY = "ticks.#"

# --- MongoDB Connection ---
try:
    print(f"Connecting to MongoDB at {MONGO_URI}...")
    client = MongoClient(MONGO_URI, appName="tickIngestionService")
    # Test connection
    client.admin.command('ping') 
    db = client.market_data # Database name
    raw_ticks_collection = db.raw_ticks
    ohlcv_1min_collection = db.OHLCV_1min
    print("MongoDB connection successful.")
except ConnectionFailure as e:
    print(f"Could not connect to MongoDB: {e}")
    exit(1)

# --- Global Buffer for Batching ---
# Writing to MongoDB one-by-one is slow.
# We'll batch writes to improve throughput.
TICK_BUFFER = []
OHLCV_BUFFER = []
MAX_BATCH_SIZE = 500
LAST_BATCH_TIME = datetime.now(timezone.utc)
BATCH_INTERVAL_SECONDS = 2 # Write every 2 seconds or when batch is full

def process_and_batch(tick_data):
    """
    Processes a single tick and adds it to the raw_ticks buffer
    and calculates/adds to the OHLCV buffer.
    """
    try:
        # 1. --- Process Raw Tick ---
        # Convert timestamp string to datetime object
        tick_time = datetime.fromisoformat(tick_data["t"].replace("Z", "+00:00"))
        
        raw_tick_doc = {
            "s": tick_data["s"], # Symbol
            "t": tick_time,      # Timestamp (datetime object)
            "p": tick_data["p"], # Price
            "v": tick_data["v"]  # Volume
            # Add other fields as necessary
        }
        TICK_BUFFER.append(raw_tick_doc)

        # 2. --- Process OHLCV Aggregation ---
        # Truncate timestamp to the beginning of the minute
        minute_bucket = tick_time.replace(second=0, microsecond=0)
        
        # Create the compound _id
        doc_id = {"s": tick_data["s"], "t": minute_bucket}

        # Define the upsert operation (as described in mongo_schema.md)
        update_operation = {
            "$setOnInsert": {"o": tick_data["p"]},
            "$min": {"l": tick_data["p"]},
            "$max": {"h": tick_data["p"]},
            "$inc": {"v": tick_data["v"]},
            "$set": {"c": tick_data["p"]}
        }
        
        # Add to OHLCV buffer as a Pymongo UpdateOne operation
        OHLCV_BUFFER.append(UpdateOne(doc_id, update_operation, upsert=True))

    except Exception as e:
        print(f"Error processing tick {tick_data}: {e}")

def flush_buffers_to_mongo():
    """
    Writes the contents of the buffers to MongoDB.
    """
    global TICK_BUFFER, OHLCV_BUFFER, LAST_BATCH_TIME
    
    try:
        if TICK_BUFFER:
            # Write raw ticks in a batch
            raw_ticks_collection.insert_many(TICK_BUFFER, ordered=False)
            print(f"Flushed {len(TICK_BUFFER)} raw ticks to MongoDB.")
            TICK_BUFFER = []

        if OHLCV_BUFFER:
            # Write OHLCV updates in a batch
            ohlcv_1min_collection.bulk_write(OHLCV_BUFFER, ordered=False)
            print(f"Flushed {len(OHLCV_BUFFER)} OHLCV updates to MongoDB.")
            OHLCV_BUFFER = []

    except Exception as e:
        print(f"Error flushing buffers to MongoDB: {e}")
        # In production, you'd have more robust error handling,
        # potentially re-queueing failed batches.
    
    LAST_BATCH_TIME = datetime.now(timezone.utc)

def rabbitmq_callback(ch, method, properties, body):
    """
    Callback function executed for each message from RabbitMQ.
    """
    global LAST_BATCH_TIME
    
    try:
        # Decode message body from bytes to string, then parse JSON
        tick_data = json.loads(body.decode('utf-8'))
        
        # print(f"Received tick: {tick_data}") # Uncomment for debugging
        process_and_batch(tick_data)

        # Acknowledge the message so RabbitMQ removes it from the queue
        ch.basic_ack(delivery_tag=method.delivery_tag)
        
        # Check if we should flush the buffers
        now = datetime.now(timezone.utc)
        time_since_last_batch = (now - LAST_BATCH_TIME).total_seconds()
        
        if (len(TICK_BUFFER) >= MAX_BATCH_SIZE or 
            time_since_last_batch >= BATCH_INTERVAL_SECONDS):
            flush_buffers_to_mongo()

    except json.JSONDecodeError:
        print(f"Could not decode message body: {body}")
        # Reject the message as it's malformed
        ch.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
    except Exception as e:
        print(f"An error occurred in callback: {e}")
        # Reject and requeue for transient errors
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)


def main():
    print("Starting ingestion service...")
    print(f"Connecting to RabbitMQ at {RABBITMQ_HOST}...")
    
    try:
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(host=RABBITMQ_HOST)
        )
        channel = connection.channel()

        # Declare the exchange (if it doesn't exist)
        channel.exchange_declare(exchange=RABBITMQ_EXCHANGE, exchange_type='topic', durable=True)
        
        # Declare the queue (if it doesn't exist)
        # durable=True means the queue will survive a broker restart
        channel.queue_declare(queue=RABBITMQ_QUEUE, durable=True)
        
        # Bind the queue to the exchange
        channel.queue_bind(
            exchange=RABBITMQ_EXCHANGE,
            queue=RABBITMQ_QUEUE,
            routing_key=RABBITMQ_ROUTING_KEY
        )

        # Set prefetch count to 1. This tells RabbitMQ to only send one
        # message at a time to this consumer. This is a form of rate limiting
        # that prevents the consumer from being overwhelmed.
        # We process it, ack it, and then RabbitMQ sends the next one.
        # This is simpler for batching than a high prefetch.
        # For *higher* throughput, you might increase this and handle
        # batching and acknowledgments more complexly.
        channel.basic_qos(prefetch_count=MAX_BATCH_SIZE)

        # Start consuming messages
        channel.basic_consume(
            queue=RABBITMQ_QUEUE,
            on_message_callback=rabbitmq_callback
            # auto_ack=False (we will manually ack messages)
        )

        print(f"[*] Waiting for messages in queue '{RABBITMQ_QUEUE}'. To exit press CTRL+C")
        channel.start_consuming()

    except pika.exceptions.AMQPConnectionError as e:
        print(f"Failed to connect to RabbitMQ: {e}")
        # In production, you would implement a retry loop
    except KeyboardInterrupt:
        print("Interrupted. Shutting down...")
        # Gracefully close connection
        if 'connection' in locals() and connection.is_open:
            connection.close()
        # Flush any remaining items in buffer before exiting
        print("Flushing final buffers...")
        flush_buffers_to_mongo()
        print("Shutdown complete.")

if __name__ == "__main__":
    main()
