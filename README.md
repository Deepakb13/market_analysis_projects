# Market Analysis Projects

This repository contains market analysis and technical research projects built
using Python. The focus is on price-based analysis, trend following, market
regimes, and portfolio-level risk management, aligned with the CMT framework.

The projects emphasize understanding market behavior and risk characteristics
rather than execution-level optimization.

---

## Projects

### 1. Market Data & Risk Analysis
- Market data acquisition and cleaning
- Log return computation
- Volatility and drawdown analysis
- Exploratory analysis of market risk characteristics

### 2. Trend Following Strategy Backtest
- Moving average–based trend strategy
- Signal generation and position logic
- Strategy vs buy-and-hold comparison
- Performance and drawdown evaluation

### 3. Market Regime & Breadth Analysis
- Regime identification using trend filters
- Analysis of market behavior across regimes
- Breadth-based insights into market strength and weakness

### 4. Regime-Based Portfolio Allocation (Exploratory)
- Conceptual multi-asset portfolio allocation framework
- Dynamic exposure adjustment based on market regimes
- Portfolio-level comparison against static allocation
- Exploratory implementation with simplified execution logic
- Focus on structural portfolio behavior rather than production-grade results


---

## Data

Index history comes from **BSE**, not Yahoo. `download_price_data()` in
`src/utils.py` reads BSE's public index archive
(`https://api.bseindia.com/BseIndiaAPI/api/IndexArchDailyPAR/w`) and caches the
fetched range as a CSV under `data/bse_index_history/`. That directory is not
committed. A request only goes back to BSE when the asked range reaches past
what the cache already holds, so repeat runs are offline and instant.

BSE indices therefore reach back to 1979, which is what makes the 20-year
windows possible. Coverage differs by index, from BSE's own archive as of
2026-12-11:

| Ticker | Index | First day | Rows |
| --- | --- | --- | --- |
| `SENSEX` | S&P BSE SENSEX | 1979-04-03 | 11,110 |
| `BSE100` | BSE 100 | 1984-04-03 | 10,134 |
| `BSE200` | BSE 200 | 1991-01-02 | 8,746 |
| `BSE500` | BSE 500 | 1999-02-01 | 6,929 |
| `BSEIT` | BSE IT | 1999-02-01 | 6,926 |
| `BSEAUTO` | BSE 500 Auto | 1999-02-01 | 6,929 |
| `BSEPHARMA` | BSE Healthcare | 1999-02-01 | 6,926 |
| `BSEMETAL` | BSE 500 Metal | 1999-02-01 | 6,929 |
| `BSEPSU` | BSE PSU | 1999-02-01 | 6,929 |
| `BSEFMCG` | BSE FMCG | 1999-02-01 | 6,926 |
| `BANKEX` | BSE BANKEX | 2002-01-01 | 6,202 |
| `MIDCAP` | BSE MidCap | 2003-04-01 | 5,885 |
| `SMALLCAP` | BSE SmallCap | 2003-04-01 | 5,885 |
| `BSEENERGY` | BSE Energy | 2005-09-16 | 5,263 |
| `BSEREALTY` | BSE 500 Realty | 2006-01-02 | 5,192 |

Individual stocks still come from `yfinance`: BSE's index archive carries
indices only, so the 45 tickers in notebooks 1 and 3 are unaffected.
`source="yfinance"` restores Yahoo for everything, indices included.

`^NSEI` (Yahoo's Nifty 50 symbol) is an NSE index with no BSE equivalent. It
resolves to `SENSEX` so the notebooks run on the long BSE history, and raises a
warning each session so the substitution is never silent. Use
`source="yfinance"` to keep Nifty 50. The chart filenames under `plots/` still
say `NIFTY_50`.

`start` is inclusive and `end` is exclusive, matching `yfinance`, so a mixed
BSE and Yahoo request lines up on the same dates.

### Request requirements

The endpoint answers HTTP 403 "Access Denied" (Akamai) unless the request looks
like a browser. It needs a desktop Chrome `User-Agent`, `Accept`,
`Accept-Language`, the `sec-ch-ua`, `sec-ch-ua-mobile` and `sec-ch-ua-platform`
trio, the `Sec-Fetch-Dest`, `Sec-Fetch-Mode` and `Sec-Fetch-Site` trio, and
`Origin` and `Referer` set to `https://www.bseindia.com`. `BSE_REQUEST_HEADERS`
in `src/utils.py` holds the exact set. No cookie or token is needed, and one
request returns the whole range (1979 to today is about 3.8 MB in roughly a
second). Some networks are blocked outright regardless of headers.

If BSE refuses or returns nothing, `download_price_data()` raises
`BseFetchError` with the reason instead of quietly falling back to Yahoo. Pass
`source="yfinance"` to use Yahoo deliberately.

### Missing data

BSE sends `0.00` for values it does not have, and `-` for empty text cells.
Both are turned into missing values, never zero:

| Field | Missing before | Notes |
| --- | --- | --- |
| `Open`, `High`, `Low` | 1995-10-05 | 2,380 rows carry `0.00` |
| `PE`, `PB`, `DivYield` | 1991-01-02 | |
| `Turnover` | 2000-06-07 | `-` before that |
| `Volume` | 2005-04-13 | `-` before that |

`Close` is present on every row back to 1979-04-03, so close-based analysis is
unaffected by the gaps. Anything that needs OHLC or valuation multiples should
start at or after the dates above.

---

## Tools Used
- Python
- pandas, numpy
- matplotlib
- `yfinance` for individual stocks
- BSE index archive for index history (see [Data](#data))

---

## Notes
- Index data comes from BSE, stock data from `yfinance` (see [Data](#data))
- Projects are research-oriented and for educational purposes
- Results are sensitive to parameter choices and simplifying assumptions
