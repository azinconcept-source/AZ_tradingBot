import pandas as pd

def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
        
    df = df.copy()
    
    if 'timestamp' not in df.columns:
        if df.index.name == 'timestamp':
            df = df.reset_index()
        elif len(df.columns) >= 6 and str(df.columns[0]) == '0':
            df.columns = ['timestamp', 'open', 'high', 'low', 'close', 'volume'] + list(df.columns[6:])
            
    if 'timestamp' in df.columns:
        # Convert timestamp to numeric if necessary
        df['timestamp'] = pd.to_numeric(df['timestamp'])
        
        # Sort by timestamp
        df = df.sort_values('timestamp')
        
        # Remove duplicate timestamps
        df = df.drop_duplicates(subset=['timestamp'], keep='last')
        
        # Convert to datetime UTC
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms', utc=True)
        
        # Set as index
        df.set_index('timestamp', inplace=True)
        
    if len(df) > 1:
        # Reindex to fill missing candles using forward fill
        freq = df.index.to_series().diff().value_counts().idxmax()
        if pd.notna(freq):
            full_index = pd.date_range(start=df.index.min(), end=df.index.max(), freq=freq)
            df = df.reindex(full_index)
            
    # Forward fill missing values
    df = df.ffill()
    
    # Return cleanly with timestamp as a column
    df = df.reset_index()
    df.rename(columns={'index': 'timestamp'}, inplace=True)
    
    return df
