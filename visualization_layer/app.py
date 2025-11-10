import dash
from dash import dcc, html
from dash.dependencies import Input, Output, State
from pymongo import MongoClient, DESCENDING
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
import os
from datetime import datetime, timedelta, timezone

# --- Configuration ---
MONGO_URI = "mongodb+srv://mk1049739:dbpassword@cluster0.zq7xuke.mongodb.net/?appName=Cluster0" #os.environ.get("MONGO_URI", "mongodb://localhost:27017/")
DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_TIME_RANGE_HOURS = 8

# --- MongoDB Connection ---
try:
    print(f"Connecting to MongoDB at {MONGO_URI}...")
    client = MongoClient(MONGO_URI, appName="dashApp")
    client.admin.command('ping')
    db = client.market_data # Database name
    ohlcv_1min_collection = db.OHLCV_1min
    print("MongoDB connection successful.")
except Exception as e:
    print(f"Could not connect to MongoDB: {e}")
    # Dash app will still run but callbacks will fail
    
# --- Helper Function to Get Data ---
def fetch_ohlcv_data(symbol, start_time, end_time):
    """
    Queries MongoDB for 1-minute OHLCV data for a given symbol and time range.
    """
    try:
        query = {
            "$and": [
                {"$or": [{"_id.s": symbol}, {"s": symbol}]},
                {
                    "$or": [
                        {"_id.t": {"$gte": start_time, "$lte": end_time}},
                        {"t": {"$gte": start_time, "$lte": end_time}}
                    ]
                }
            ]
        }

        # Sort by time, most recent first; include fallback for flat schema
        cursor = ohlcv_1min_collection.find(query).sort([
            ("_id.t", DESCENDING),
            ("t", DESCENDING)
        ]).limit(2000)

        data = list(cursor)

        if not data:
            print(f"No data found for {symbol} in time range.")
            return pd.DataFrame()

        # Normalize documents that may use either nested or flat schema
        normalized_rows = []
        for doc in data:
            row = {}
            doc_id = doc.get("_id")
            if isinstance(doc_id, dict):
                row["s"] = doc_id.get("s")
                row["t"] = doc_id.get("t")
            else:
                row["s"] = doc.get("s")
                row["t"] = doc.get("t")

            for field in ("o", "h", "l", "c", "v"):
                row[field] = doc.get(field)

            # Skip incomplete rows
            if row.get("s") and row.get("t"):
                normalized_rows.append(row)

        if not normalized_rows:
            print(f"No usable documents found for {symbol} (schema mismatch).")
            return pd.DataFrame()

        df = pd.DataFrame(normalized_rows)
        df = df.sort_values(by="t", ascending=True)

        print(f"Fetched {len(df)} data points for {symbol}.")
        return df
        
    except Exception as e:
        print(f"Error fetching data from MongoDB: {e}")
        return pd.DataFrame()

# --- Initialize Dash App ---
# Use a modern, responsive theme
app = dash.Dash(__name__, external_stylesheets=['https://codepen.io/chriddyp/pen/bWLwgP.css'])
app.title = "Stock Data Warehouse"

# --- App Layout ---
app.layout = html.Div([
    html.H1(
        "Stock Tick Data Warehouse Viewer", 
        style={'textAlign': 'center', 'fontFamily': 'Arial, sans-serif'}
    ),
    
    html.Div([
        html.Label("Enter Stock Symbol:"),
        dcc.Input(
            id='symbol-input',
            value=DEFAULT_SYMBOL,
            type='text',
            style={'marginLeft': '10px', 'marginRight': '20px'}
        ),
        html.Button(
            'Load Data', 
            id='submit-button', 
            n_clicks=0
        ),
    ], style={'textAlign': 'center', 'padding': '20px'}),
    
    # Chart type selector
    html.Div([
        html.Label("Select Chart Type:", style={'marginRight': '10px', 'fontWeight': 'bold'}),
        dcc.RadioItems(
            id='chart-type-selector',
            options=[
                {'label': ' Plotly Interactive Chart', 'value': 'plotly'},
                {'label': ' TradingView Lightweight Charts', 'value': 'tradingview'}
            ],
            value='plotly',
            inline=True,
            style={'display': 'inline-block'}
        ),
    ], style={'textAlign': 'center', 'padding': '10px 20px', 'backgroundColor': '#f0f0f0', 'borderRadius': '5px', 'margin': '10px auto', 'width': 'fit-content'}),
    
    # Container for charts - only one will be visible at a time
    html.Div([
        # Plotly chart
        dcc.Loading(
            id="loading-spinner-plotly",
            type="circle",
            children=dcc.Graph(id='candlestick-chart', style={'display': 'block'})
        ),
        # TradingView Lightweight Charts
        html.Div([
            html.Div(id='tradingview-chart', style={'width': '100%', 'height': '600px'}),
        ], id='tradingview-container', style={'display': 'none', 'padding': '20px'}),
    ]),
    
    # Hidden div to store the fetched data as JSON
    dcc.Store(id='chart-data-store')
])

# --- Callbacks ---
@app.callback(
    [Output('candlestick-chart', 'style'),
     Output('tradingview-container', 'style')],
    [Input('chart-type-selector', 'value')]
)
def toggle_chart_type(chart_type):
    """
    Toggle visibility between Plotly and TradingView charts.
    """
    if chart_type == 'plotly':
        return {'display': 'block'}, {'display': 'none'}
    else:
        return {'display': 'none'}, {'display': 'block', 'padding': '20px'}

@app.callback(
    Output('chart-data-store', 'data'),
    [Input('submit-button', 'n_clicks')],
    [State('symbol-input', 'value')]
)
def update_data_store(n_clicks, input_symbol):
    """
    Called when the 'Load Data' button is clicked.
    Fetches data from MongoDB and stores it in the dcc.Store.
    """
    if not input_symbol:
        return "" # No data
        
    symbol = input_symbol.upper().strip()
    
    # Define time range (e.g., last 8 hours)
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(hours=DEFAULT_TIME_RANGE_HOURS)
    
    df = fetch_ohlcv_data(symbol, start_time, end_time)
    
    if df.empty:
        return "" # No data
        
    # Convert DataFrame to JSON and store it
    return df.to_json(orient='split', date_format='iso')

@app.callback(
    Output('candlestick-chart', 'figure'),
    [Input('chart-data-store', 'data')],
    [State('symbol-input', 'value')]
)
def update_chart(json_data, symbol):
    """
    Called when the data in dcc.Store changes.
    Renders the candlestick chart using the stored JSON data.
    """
    if not json_data:
        # Return an empty figure with an annotation
        return {
            "layout": {
                "title": f"No data found for '{symbol}'. Is the ingestion service running?",
                "xaxis": {"visible": False},
                "yaxis": {"visible": False},
                "annotations": [{
                    "text": "No data found.",
                    "xref": "paper",
                    "yref": "paper",
                    "showarrow": False,
                    "font": {"size": 20}
                }]
            }
        }
        
    # Convert JSON back to DataFrame
    df = pd.read_json(json_data, orient='split')
    # Convert timestamp column back to datetime (was stringified)
    df['t'] = pd.to_datetime(df['t'])

    # Create a figure with linked price/volume axes for clarity
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Candlestick(
            x=df['t'],
            open=df['o'],
            high=df['h'],
            low=df['l'],
            close=df['c'],
            name=symbol
        ),
        secondary_y=False
    )

    # Add Volume as a bar chart on a secondary y-axis
    fig.add_trace(
        go.Bar(
            x=df['t'],
            y=df['v'],
            name="Volume",
            marker_color='rgba(0,100,200,0.5)'
        ),
        secondary_y=True
    )
    
    # Update layout
    fig.update_layout(
        title=f"1-Minute OHLCV for {symbol.upper()}",
        xaxis_title="Time",
        yaxis_title="Price ($)",
        yaxis2_title="Volume",
        xaxis_rangeslider_visible=False, # Hide the range slider
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1
        ),
        margin=dict(l=50, r=50, t=80, b=50)
    )

    return fig

@app.callback(
    Output('tradingview-chart', 'children'),
    [Input('chart-data-store', 'data'),
     Input('chart-type-selector', 'value')],
    [State('symbol-input', 'value')]
)
def update_tradingview_chart(json_data, chart_type, symbol):
    """
    Called when the data changes or user switches to TradingView chart.
    Renders the TradingView Lightweight Chart using custom JavaScript.
    """
    if chart_type != 'tradingview':
        return html.Div()
    
    if not json_data:
        return html.Div([
            html.H3(f"No data found for '{symbol}'", style={'textAlign': 'center', 'color': '#666'}),
            html.P("Is the ingestion service running?", style={'textAlign': 'center'})
        ])
    
    # Convert JSON back to DataFrame
    df = pd.read_json(json_data, orient='split')
    df['t'] = pd.to_datetime(df['t'])
    
    # Prepare data for TradingView Lightweight Charts
    # Convert timestamps to Unix timestamps (seconds)
    candlestick_data = []
    volume_data = []
    
    for _, row in df.iterrows():
        timestamp = int(row['t'].timestamp())
        candlestick_data.append({
            'time': timestamp,
            'open': float(row['o']),
            'high': float(row['h']),
            'low': float(row['l']),
            'close': float(row['c'])
        })
        volume_data.append({
            'time': timestamp,
            'value': float(row['v']),
            'color': 'rgba(0, 150, 136, 0.5)' if row['c'] >= row['o'] else 'rgba(255,82,82, 0.5)'
        })
    
    # Create the JavaScript code to render the chart
    chart_script = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
    </head>
    <body style="margin: 0; padding: 0;">
        <div id="tv-chart-container" style="width: 100%; height: 600px;"></div>
        <script>
            window.addEventListener('load', function() {{
                const chartData = {candlestick_data};
                const volumeData = {volume_data};
                
                const container = document.getElementById('tv-chart-container');
                
                if (!window.LightweightCharts) {{
                    console.error('Lightweight Charts library not loaded');
                    container.innerHTML = '<p style="text-align: center; padding: 20px; color: red;">Error: Chart library failed to load</p>';
                    return;
                }}
                
                const chart = window.LightweightCharts.createChart(container, {{
                    width: container.clientWidth,
                    height: 600,
                    layout: {{
                        background: {{ type: 'solid', color: '#ffffff' }},
                        textColor: '#333',
                    }},
                    grid: {{
                        vertLines: {{ color: '#e1e1e1' }},
                        horzLines: {{ color: '#e1e1e1' }},
                    }},
                    crosshair: {{
                        mode: window.LightweightCharts.CrosshairMode.Normal,
                    }},
                    rightPriceScale: {{
                        borderColor: '#cccccc',
                    }},
                    timeScale: {{
                        borderColor: '#cccccc',
                        timeVisible: true,
                        secondsVisible: false,
                    }},
                }});
                
                // Add candlestick series
                const candlestickSeries = chart.addCandlestickSeries({{
                    upColor: '#26a69a',
                    downColor: '#ef5350',
                    borderVisible: false,
                    wickUpColor: '#26a69a',
                    wickDownColor: '#ef5350',
                }});
                candlestickSeries.setData(chartData);
                
                // Add volume series
                const volumeSeries = chart.addHistogramSeries({{
                    color: '#26a69a',
                    priceFormat: {{
                        type: 'volume',
                    }},
                    priceScaleId: '',
                    scaleMargins: {{
                        top: 0.8,
                        bottom: 0,
                    }},
                }});
                volumeSeries.setData(volumeData);
                
                // Make chart responsive
                window.addEventListener('resize', () => {{
                    chart.applyOptions({{ width: container.clientWidth }});
                }});
                
                // Fit content
                chart.timeScale().fitContent();
            }});
        </script>
    </body>
    </html>
    """
    
    return html.Div([
        html.H3(f"TradingView Chart - {symbol.upper()}", style={'textAlign': 'center', 'marginBottom': '20px'}),
        html.Iframe(
            srcDoc=chart_script,
            style={'width': '100%', 'height': '650px', 'border': 'none'}
        )
    ])

# --- Run the App ---
if __name__ == '__main__':
    # Set debug=True for development (auto-reloads on code change)
    app.run(debug=True, host='0.0.0.0', port=8050)
