Architecture Design Decisions

This document details the "why" behind the technology choices for each layer of the stock tick warehouse.

1. Data Ingestion Layer (RabbitMQ)

Why a Message Queue?

Decoupling: The primary benefit is decoupling the data producers (market feeds) from the data consumers (storage layer). If the database slows down or goes offline for maintenance, the message queue buffers the incoming ticks, preventing any data loss. The ingestion service can catch up once the database is back online.

Buffering & Load Management: Market data can be "spiky," with extremely high volume at market open/close. RabbitMQ smooths out these spikes, feeding data to the database at a consistent, manageable pace.

Scalability: You can easily scale the number of ingestion consumers. As data volume grows, you can run multiple instances of the consumer.py script, all reading from the same queue, to parallelize the writes to MongoDB.

Why RabbitMQ?

Simplicity & Reliability: RabbitMQ is a mature, reliable, and well-documented message broker that is simpler to set up for this use case than alternatives like Apache Kafka.

Flexible Routing: Using a "topic" exchange in RabbitMQ, you can route different symbols (e.g., ticks.us.AAPL, ticks.crypto.BTCUSD) to different queues if needed, allowing for more granular processing.

2. Storage Layer (MongoDB)

Why NoSQL? Why MongoDB?

Flexible Schema: Tick data structures can vary by asset class (stocks, options, crypto). MongoDB's document model easily accommodates these variations without requiring rigid schema migrations.

Horizontal Scalability: MongoDB is built to scale out (shard) across multiple servers. A single stock symbol can generate billions of documents. MongoDB can partition this data (e.g., by symbol and time range) across a cluster, ensuring that performance doesn't degrade as data grows.

Developer Experience: Its query language (MQL) and driver support (especially for Python) are excellent and intuitive.

Core Storage Strategy

This architecture uses two distinct collection types to serve two different query patterns. This is the key to a high-performance system.

1. Raw Ticks: MongoDB Time-Series Collection

Purpose: To store every single tick for audit, back-testing, and high-resolution analysis.

Why Time-Series? This is a specialized collection type in MongoDB (available since 5.0) explicitly designed for this use case.

High-Speed Ingestion: Optimized for high-throughput, append-only time-stamped data.

Massive Storage Efficiency: Uses columnar compression, significantly reducing the disk space and RAM footprint (often by 50-80%+) compared to a standard collection.

Fast Time-Based Queries: Data is physically organized on disk by time, making queries for a specific time range (e.g., "all ticks for AAPL between 9:30 and 9:31 AM") extremely fast.

2. Aggregated OHLCV: Standard Collection

Purpose: To power 99% of user-facing dashboards and visualizations.

Why? A candlestick chart for a 1-year period doesn't need to query billions of raw ticks. Doing so would be incredibly slow and expensive.

How: The ingestion service (consumer.py) will perform a "write-time aggregation." When it processes ticks, it will also update a separate OHLCV_1min collection.

It maintains the "open" for that minute.

It continuously updates the "high" and "low".

It increments the "volume".

At the end of the minute, it sets the "close" price.

Benefit: When the visualization layer needs 1-minute data for AAPL for the last 3 days, it queries this tiny (by comparison) aggregated collection. A query that might have taken minutes now takes milliseconds.

3. Visualization Layer (Plotly Dash)

Why Plotly Dash?

Python-Native: The entire application, from data-fetching logic (using pymongo) to UI components, is written in Python. This eliminates the need for a separate frontend team or JavaScript framework.

Powerful Components: Comes with a rich set of interactive components (dcc.Graph, dcc.Dropdown, dcc.DatePickerRange).

Interactive: Dash applications are "stateful." A user selecting "TSLA" from a dropdown can trigger a Python callback that re-queries MongoDB for TSLA data and updates the candlestick chart, all without a page reload.

Alternative: Grafana

Pros:

Zero Code: You can build stunning, auto-refreshing dashboards entirely through a web UI.

MongoDB Plugin: Has a first-party plugin to connect directly to MongoDB and build visualizations.

Alerting: Built-in alerting engine (e.g., "alert me if AAPL volume spikes 50%").

Cons:

Less Customization: Less flexible than Dash for highly custom UI, complex data transformations, or non-standard analytics.

Conclusion: Grafana is an excellent choice for internal monitoring or proof-of-concept dashboards. Plotly Dash is superior for building a polished, custom, user-facing product.