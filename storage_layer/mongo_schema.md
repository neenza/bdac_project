MongoDB Schema DefinitionsThis file defines the recommended schemas and indexes for the MongoDB collections.We will use one database (e.g., market_data) with two primary collections.1. raw_ticks (Time-Series Collection)This collection stores every individual tick.Collection Creation (MongoSH):db.createCollection(
   "raw_ticks",
   {
      timeseries: {
         timeField: "t",        // The field representing the timestamp
         metaField: "s",        // The field representing the data source/symbol
         granularity: "milliseconds" // The expected frequency of data
      },
      expireAfterSeconds: 2629746 // Optional: auto-delete data after ~1 month
   }
)
Document Structure (Example):{
  // "metaField"
  "s": "AAPL", // Symbol (Indexed by 'metaField')

  // "timeField"
  "t": "2025-11-03T11:15:01.123Z", // (ISODate) Tick Timestamp

  // Other tick data
  "p": 145.12,  // Price
  "v": 100,     // Volume
  "c": ["H", "N"], // Conditions
  "e": "NASDAQ" // Exchange
}
Indexes:The time-series collection automatically creates an efficient compound index on t and s. No other indexes are typically needed for this collection.2. OHLCV_1min (Standard Collection)This collection stores pre-aggregated 1-minute "bars" or "candles" to power fast charting.Collection Creation (MongoSH):db.createCollection("OHLCV_1min")Document Structure (Example):A compound _id is used to enforce uniqueness per symbol per minute.{
  "_id": {
    "s": "AAPL",
    "t": "2025-11-03T11:15:00.000Z" // (ISODate) The start of the minute-bucket
  },
  "o": 145.10, // Open price for this minute
  "h": 145.15, // High price seen during this minute
  "l": 145.08, // Low price seen during this minute
  "c": 145.12, // Close price (the last price seen in this minute)
  "v": 15200 // Total volume traded during this minute
}
How to Update (Logic for Ingestion Service):The ingestion service will use an upsert operation with aggregation operators to create and update these documents in real-time.Example pymongo logic:# Assume 'tick' is the incoming data:
# tick = {"s": "AAPL", "t": ISODate("..."), "p": 145.12, "v": 100}

# 1. Truncate timestamp to the beginning of the minute
minute_bucket = tick["t"].replace(second=0, microsecond=0)

# 2. Create the compound _id
doc_id = {"s": tick["s"], "t": minute_bucket}

# 3. Define the upsert operation
update_operation = {
    "$setOnInsert": {
        "o": tick["p"]  # Set 'open' only when the document is first created
    },
    "$min": {
        "l": tick["p"]  # Set 'low' to the new tick price if it's lower
    },
    "$max": {
        "h": tick["p"]  # Set 'high' to the new tick price if it's higher
    },
    "$inc": {
        "v": tick["v"]  # Add to the total volume
    },
    "$set": {
        "c": tick["p"]  # Always update 'close' to the latest tick price
    }
}

# 4. Execute in MongoDB
# This command finds the doc or creates it, and atomically applies all updates
db.OHLCV_1min.update_one(doc_id, update_operation, upsert=True)
Indexes:We need a compound index to allow fast querying by symbol and time range (the most common query for charting).// Create in MongoSH
db.OHLCV_1min.createIndex(
  { "_id.s": 1, "_id.t": -1 } // 1 = ascending, -1 = descending (latest first)
)
This index perfectly supports queries like: "Get all 1-minute bars for AAPL from last Tuesday to today, in order."