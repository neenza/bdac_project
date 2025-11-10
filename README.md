Scalable Stock Tick Data Warehouse

This project outlines the architecture and implementation of a scalable, three-layer data warehouse designed to capture, store, and visualize real-time stock tick data.

Core Architecture

The system is broken into three distinct layers, ensuring separation of concerns, scalability, and maintainability.

1. Data Ingestion Layer

Technology: RabbitMQ (or other message queue like Kafka)

Purpose: To capture high-velocity, real-time market ticks from one or more data providers (e.g., Polygon.io, Alpaca). The message queue acts as a durable buffer, decoupling the data producers from the data consumers (our storage layer). This prevents data loss during storage downtime or processing spikes.

2. Storage Layer

Technology: MongoDB

Purpose: To persistently store the vast amount of incoming data.

Raw Ticks: A MongoDB Time-Series Collection is used to store every individual tick. This collection is highly optimized for time-based queries, high-throughput ingestion, and efficient storage (compression).

Aggregated Data (OHLCV): A separate, standard MongoDB collection stores pre-calculated OHLCV (Open, High, Low, Close, Volume) data in discrete time buckets (e.g., 1-minute, 1-hour). This is a form of materialized view that makes historical charting and analysis extremely fast, as the heavy computation is done once on ingestion rather than on every query.

3. Visualization Layer

Technology: Plotly Dash (or Grafana)

Purpose: To provide a user-facing dashboard for querying and visualizing the market data.

Plotly Dash: A Python-based framework ideal for creating interactive, data-driven web applications. It can query the MongoDB "aggregated_OHLCV" collection directly to build candlestick charts, volume heatmaps, and other analytics.

Grafana: A popular open-source dashboarding tool that has a dedicated MongoDB plugin. It can be pointed at both the raw and aggregated collections to create powerful, auto-refreshing dashboards with less custom code.

Project Structure

.
├── README.md                 # This file
├── architecture_design.md    # Detailed design decisions
├── local_setup_guide.md      # Guide to run locally (NEW)
├── storage_layer/
│   └── mongo_schema.md       # MongoDB collection schemas
├── ingestion_service/
│   ├── binance_producer.py   # (NEW) Connects to Binance, publishes to RabbitMQ
│   └── consumer.py           # Python service to read from RabbitMQ -> MongoDB
├── visualization_layer/
│   └── app.py                # Plotly Dash application
└── requirements.txt          # Python dependencies


Deployment & Operation (Conceptual)

Setup Infrastructure:

Deploy a RabbitMQ cluster.

Deploy a MongoDB cluster (e.g., using MongoDB Atlas, which provides managed time-series collections).

Create the necessary databases and collections as defined in mongo_schema.md.

Run Ingestion Service:

Deploy the ingestion_service/consumer.py script as a persistent service (e.g., in a Docker container, Kubernetes pod, or as a systemd service).

This service will continuously listen to RabbitMQ and write data to MongoDB.

Run Visualization Service:

Deploy the visualization_layer/app.py as a web server (e.g., using Gunicorn + Nginx, or on a platform like Heroku/Vercel).

Users can access the URL of this service to view the dashboards.

Start Data Feed:

Begin publishing tick data from your market data provider to the RabbitMQ exchange.