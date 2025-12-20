import numpy as np
import pandas as pd
import yfinance as yf

# --------------------------------------------------
# DATA FETCHING
# --------------------------------------------------


def download_price_data(tickers, start, end):
    """
    Download adjusted close price data using yfinance
    """
    data = yf.download(tickers, start=start, end=end)
    if 'Close' in data.columns:
        return data['Close']
    return data


# --------------------------------------------------
# DATA CLEANING
# --------------------------------------------------

def clean_price_data(price_df):
    """
    Basic cleaning: drop rows with missing values
    """
    price_df = price_df.copy()
    price_df = price_df.dropna()
    return price_df


# --------------------------------------------------
# RETURN & RISK CALCULATIONS
# --------------------------------------------------

def calculate_log_returns(price_series):
    """
    Calculate log returns for a price series
    """
    return np.log(price_series / price_series.shift(1))


def calculate_simple_returns(price_df):
    """
    Calculate simple returns for multiple assets
    """
    return price_df.pct_change().dropna()


def calculate_drawdown(price_series):
    """
    Calculate drawdown series
    """
    cumulative = price_series / price_series.cummax()
    drawdown = cumulative - 1
    return drawdown


def calculate_cagr(equity_curve, periods_per_year=252):
    """
    Calculate CAGR from an equity curve
    """
    total_periods = len(equity_curve)
    if total_periods == 0:
        return np.nan
    return (equity_curve.iloc[-1] ** (periods_per_year / total_periods)) - 1


# --------------------------------------------------
# TECHNICAL INDICATORS
# --------------------------------------------------

def calculate_sma(price_series, window):
    """
    Simple moving average
    """
    return price_series.rolling(window).mean()


# --------------------------------------------------
# STRATEGY UTILITIES
# --------------------------------------------------

def generate_crossover_signal(short_sma, long_sma):
    """
    Generate long-only crossover signal
    """
    signal = np.where(short_sma > long_sma, 1, 0)
    return pd.Series(signal, index=short_sma.index)


def backtest_strategy(returns, position):
    """
    Apply position to returns (shifted to avoid look-ahead bias)
    """
    strategy_returns = returns * position.shift(1)
    return strategy_returns.dropna()
