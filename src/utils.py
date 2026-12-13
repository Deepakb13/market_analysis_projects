"""Shared helpers for the market analysis notebooks.

Price history comes from two sources:

* **BSE** publishes daily index history back to 3 April 1979 from a public JSON
  endpoint, so BSE indices (SENSEX and friends) are fetched from there by
  default and cached under ``data/bse_index_history/``.
* **yfinance** covers individual stocks, and anything else that is not a BSE
  index.

``download_price_data`` keeps its original signature: notebooks still call
``(tickers, start, end)`` and get back a DataFrame of close prices indexed by
date with one column per requested ticker, so no notebook code changes.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

# --------------------------------------------------
# DATA SOURCES
# --------------------------------------------------

# BSE's index archive endpoint. One request returns the whole requested range
# (1979 to today is about 3.8 MB and one second) and needs no cookie or token,
# but it sits behind Akamai and rejects any request missing the browser headers
# below. Drop the sec-ch-ua trio or the Sec-Fetch-* trio and it answers 403
# "Access Denied".
BSE_API_URL = "https://api.bseindia.com/BseIndiaAPI/api/IndexArchDailyPAR/w"

BSE_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "sec-ch-ua": '"Chromium";v="131", "Not_A Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site",
    "Origin": "https://www.bseindia.com",
    "Referer": "https://www.bseindia.com/",
}

# First day BSE has index history for. Requests always start here; BSE returns
# whatever exists for the index, so a younger index simply starts later.
BSE_FIRST_DATE = "03/04/1979"

# Ticker -> the ``index`` code the archive endpoint expects. These are BSE's own
# codes and are not the short names used in BSE's bhavcopy files (BANKEX is
# requested as SIBANK, for example).
BSE_INDEX_CODES = {
    "SENSEX": "SENSEX",
    "BSE100": "BSE100",
    "BSE200": "BSE200",
    "BSE500": "BSE500",
    "BANKEX": "SIBANK",
    "MIDCAP": "BSEMID",
    "SMALLCAP": "BSESML",
    "BSEIT": "SI1000",
    "BSEAUTO": "SI1900",
    "BSEPHARMA": "SI0800",
    "BSEMETAL": "SI1200",
    "BSEREALTY": "SIREAL",
    "BSEENERGY": "SPBSENIP",
    "BSEPSU": "SIBPSU",
    "BSEFMCG": "SI0600",
}

# Extra spellings. ``^BSESN`` is Yahoo's symbol for SENSEX, so it is the same
# index under another name and stays quiet. ``^NSEI`` is Nifty 50, an NSE index
# with no BSE equivalent; it resolves to SENSEX because that is the series these
# notebooks are moving onto now that a 20-year index history is needed, and it
# warns so the substitution is never silent. Pass source="yfinance" for Nifty 50.
BSE_INDEX_ALIASES = {
    "^BSESN": "SENSEX",
    "SENSEX.BO": "SENSEX",
    "^NSEI": "SENSEX",
}

# Aliases that point at a different index, with the note shown when they are used.
BSE_INDEX_SUBSTITUTIONS = {
    "^NSEI": "Nifty 50 (NSE) is not published by BSE, so SENSEX is used instead",
}

# Columns cached on disk and returned by load_bse_index().
BSE_COLUMNS = [
    "Open",
    "High",
    "Low",
    "Close",
    "PE",
    "PB",
    "DivYield",
    "Volume",
    "Turnover",
]

DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[1] / "data" / "bse_index_history"

_WARNED_SUBSTITUTIONS = set()


class BseFetchError(RuntimeError):
    """Raised when BSE refuses an index history request or answers with no data."""


def bse_index_name(ticker):
    """Return the canonical BSE index name for ``ticker``, or None if it is not one."""
    key = str(ticker).strip().upper()
    if key in BSE_INDEX_ALIASES:
        return BSE_INDEX_ALIASES[key]
    if key in BSE_INDEX_CODES:
        return key
    return None


def bse_index_code(ticker):
    """Return BSE's archive code for ``ticker``, or None if it is not a BSE index."""
    name = bse_index_name(ticker)
    return BSE_INDEX_CODES[name] if name else None


def _warn_if_substituted(ticker):
    key = str(ticker).strip().upper()
    note = BSE_INDEX_SUBSTITUTIONS.get(key)
    if note is None or key in _WARNED_SUBSTITUTIONS:
        return
    _WARNED_SUBSTITUTIONS.add(key)
    warnings.warn(
        f"download_price_data: {note}. Pass source='yfinance' to keep the "
        f"original series.",
        stacklevel=3,
    )


def _bse_url(api_code, fmdt, todt):
    # Dates go in as DD/MM/YYYY with literal slashes; BSE rejects encoded ones.
    return (
        f"{BSE_API_URL}?fmdt={fmdt}&index={urllib.parse.quote(api_code)}"
        f"&period=D&todt={todt}"
    )


def _fetch_bse_index(api_code, fmdt, todt):
    """Fetch raw daily rows for one index from BSE."""
    request = urllib.request.Request(
        _bse_url(api_code, fmdt, todt), headers=BSE_REQUEST_HEADERS
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = " ".join(exc.read().decode("utf-8", "replace").split())[:200]
        except Exception:
            pass
        raise BseFetchError(
            f"BSE refused the index history request for {api_code} "
            f"(HTTP {exc.code} {exc.reason}). The endpoint needs the full browser "
            f"header set in BSE_REQUEST_HEADERS, including the sec-ch-ua and "
            f"Sec-Fetch-* headers, and it blocks some networks outright. Pass "
            f"source='yfinance' to fall back to Yahoo. Response: {detail}"
        ) from exc
    except urllib.error.URLError as exc:
        raise BseFetchError(
            f"Could not reach BSE for {api_code}: {exc.reason}. "
            f"Pass source='yfinance' to fall back to Yahoo."
        ) from exc

    try:
        payload = json.loads(raw)
    except ValueError as exc:
        detail = " ".join(raw.decode("utf-8", "replace").split())[:200]
        raise BseFetchError(
            f"BSE returned a non-JSON response for {api_code}: {detail}"
        ) from exc

    rows = payload.get("Table") or []
    if not rows:
        raise BseFetchError(
            f"BSE returned no rows for index code {api_code} ({fmdt} to {todt}). "
            f"The code is probably wrong: check it against BSE_INDEX_CODES. "
            f"Pass source='yfinance' to fall back to Yahoo."
        )
    return rows


def _normalise_bse_rows(rows):
    """Turn BSE's JSON rows into a clean daily frame, keeping missing data missing.

    * I_open / I_high / I_low are 0.00 on every row before 5 Oct 1995.
    * I_pe / I_pb / I_yl are 0.00 before 2 Jan 1991.
    * Volume starts 13 Apr 2005 and Turnover 7 Jun 2000; before that BSE sends
      "-", which becomes NaN.

    An index level or ratio of zero is not a real observation, so every zero in
    those columns is treated as missing rather than kept as a value.
    """
    frame = pd.DataFrame(rows).rename(
        columns={
            "tdate": "Date",
            "I_open": "Open",
            "I_high": "High",
            "I_low": "Low",
            "I_close": "Close",
            "I_pe": "PE",
            "I_pb": "PB",
            "I_yl": "DivYield",
        }
    )
    absent = [c for c in ["Date"] + BSE_COLUMNS if c not in frame.columns]
    if absent:
        raise BseFetchError(
            f"BSE response is missing expected fields: {', '.join(absent)}. "
            f"The API shape may have changed; check _normalise_bse_rows()."
        )
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    frame = (
        frame.dropna(subset=["Date"])
        .drop_duplicates(subset=["Date"])
        .set_index("Date")
        .sort_index()
    )
    for column in ("Open", "High", "Low", "PE", "PB", "DivYield"):
        frame[column] = pd.to_numeric(frame.get(column), errors="coerce").replace(
            0.0, np.nan
        )
    for column in ("Volume", "Turnover"):
        frame[column] = pd.to_numeric(frame.get(column), errors="coerce")
    return frame[BSE_COLUMNS]


def _cache_paths(index_name, cache_dir):
    stem = index_name.lower()
    return Path(cache_dir) / f"{stem}.csv", Path(cache_dir) / f"{stem}.meta.json"


def _read_cache(index_name, cache_dir):
    csv_path, meta_path = _cache_paths(index_name, cache_dir)
    if not csv_path.exists():
        return None, {}
    try:
        frame = pd.read_csv(csv_path, index_col=0, parse_dates=True)
    except Exception:
        return None, {}
    if frame.empty:
        return None, {}
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            meta = {}
    return frame.reindex(columns=BSE_COLUMNS), meta


def _write_cache(index_name, frame, cache_dir, meta):
    csv_path, meta_path = _cache_paths(index_name, cache_dir)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    for path, write in (
        (csv_path, lambda tmp: frame.to_csv(tmp, index_label="Date")),
        (meta_path, lambda tmp: Path(tmp).write_text(json.dumps(meta, indent=2) + "\n")),
    ):
        tmp = path.with_suffix(path.suffix + ".tmp")
        write(tmp)
        os.replace(tmp, path)


def load_bse_index(ticker, start=None, end=None, cache_dir=None):
    """Return BSE daily history for one index as a DataFrame indexed by date.

    The fetched range is cached as a CSV plus a JSON sidecar under
    ``data/bse_index_history/``. BSE is only asked again when the requested range
    reaches past what the cache already covers, so repeat runs stay offline.

    ``start`` is inclusive and ``end`` is exclusive, matching yfinance, so a
    mixed BSE and yfinance request lines up on the same dates.
    """
    index_name = bse_index_name(ticker)
    if index_name is None:
        raise ValueError(
            f"{ticker!r} is not a known BSE index. Known codes: "
            f"{', '.join(sorted(BSE_INDEX_CODES))}."
        )
    api_code = BSE_INDEX_CODES[index_name]
    cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
    today = pd.Timestamp.today().normalize()
    start_ts = pd.Timestamp(start) if start is not None else None
    end_ts = pd.Timestamp(end) if end is not None else today

    cached, meta = _read_cache(index_name, cache_dir)
    needs_fetch = cached is None
    if not needs_fetch:
        fetched_from = pd.Timestamp(meta.get("fetched_from") or "1979-04-03")
        fetched_through = pd.Timestamp(meta.get("fetched_through") or cached.index.max())
        if end_ts > fetched_through or (start_ts is not None and start_ts < fetched_from):
            needs_fetch = True

    if needs_fetch:
        fetch_to = max(end_ts, today)
        rows = _fetch_bse_index(api_code, BSE_FIRST_DATE, fetch_to.strftime("%d/%m/%Y"))
        frame = _normalise_bse_rows(rows)
        _write_cache(
            index_name,
            frame,
            cache_dir,
            {
                "index": index_name,
                "api_code": api_code,
                "fetched_from": "1979-04-03",
                "fetched_through": fetch_to.strftime("%Y-%m-%d"),
                "fetched_at": pd.Timestamp.now().isoformat(timespec="seconds"),
                "rows": int(len(frame)),
                "first_date": frame.index.min().strftime("%Y-%m-%d"),
                "last_date": frame.index.max().strftime("%Y-%m-%d"),
            },
        )
    else:
        frame = cached

    if start_ts is not None:
        frame = frame[frame.index >= start_ts]
    if end_ts is not None:
        frame = frame[frame.index < end_ts]
    return frame


def _yfinance_close(tickers, start, end):
    """Close prices from yfinance, in the shape the notebooks already expect."""
    data = yf.download(tickers, start=start, end=end)
    close = data["Close"] if "Close" in getattr(data, "columns", []) else data
    if isinstance(close, pd.Series):
        # Older yfinance returns flat columns for a single ticker; the notebooks
        # index the result by ticker name, so keep one column named after it.
        name = tickers if isinstance(tickers, str) else list(tickers)[0]
        close = close.to_frame(name)
    return close


def download_price_data(tickers, start=None, end=None, source="auto", cache_dir=None):
    """Download close price data, one column per ticker.

    BSE indices (SENSEX, BSE500, BANKEX, ... see ``BSE_INDEX_CODES``) come from
    BSE's own archive, which runs back to 1979. Everything else, including the
    individual stocks, still comes from yfinance.

    Parameters
    ----------
    tickers : str or list of str
    start, end : str or date, optional
        ``start`` inclusive, ``end`` exclusive (yfinance's convention).
    source : {"auto", "bse", "yfinance"}
        ``"auto"`` (default) sends BSE indices to BSE and the rest to yfinance.
        ``"yfinance"`` restores the original all-Yahoo behaviour.
        ``"bse"`` requires every ticker to be a BSE index and raises otherwise.
    cache_dir : path, optional
        Where the BSE cache lives. Defaults to ``data/bse_index_history/`` in
        the repository root.

    Returns
    -------
    pandas.DataFrame
        Close prices indexed by date, columns in the order requested.
    """
    if source not in ("auto", "bse", "yfinance"):
        raise ValueError(f"source must be 'auto', 'bse' or 'yfinance', not {source!r}")

    names = [tickers] if isinstance(tickers, str) else list(tickers)
    order = list(dict.fromkeys(names))
    bse_names = [t for t in order if source != "yfinance" and bse_index_name(t)]
    other_names = [t for t in order if t not in bse_names]

    if source == "bse" and other_names:
        raise ValueError(
            f"source='bse' only handles BSE indices, but these are not: "
            f"{', '.join(other_names)}. Known codes: "
            f"{', '.join(sorted(BSE_INDEX_CODES))}."
        )

    frames = []
    if bse_names:
        for name in bse_names:
            _warn_if_substituted(name)
        frames.append(
            pd.DataFrame(
                {name: load_bse_index(name, start, end, cache_dir)["Close"] for name in bse_names}
            )
        )
    if other_names:
        frames.append(
            _yfinance_close(other_names if not isinstance(tickers, str) else tickers, start, end)
        )

    if len(frames) == 1:
        combined = frames[0]
    else:
        combined = pd.concat(frames, axis=1).sort_index()
    return combined[order] if set(order) <= set(combined.columns) else combined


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
