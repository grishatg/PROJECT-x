# ARCHITECTURE.md

## Stack
- **Python 3.11+**, **Streamlit** dashboard, **SQLite** (via SQLAlchemy 2.0),
  **APScheduler** for polling, **pandas/numpy**, **`ta`** indicators, **plotly** charts.
- Secrets in a gitignored **`.env`** (`python-dotenv`); user settings in **`config.yaml`**.

## Data flow

```
                ┌─────────────────────────────────────────────┐
  Revolut CSV → │ importers/ (csv_import, manual, symbols)     │
  Manual entry →│   parse → transactions → average-cost pool   │
                └───────────────┬─────────────────────────────┘
                                ▼
                      SQLite (models.py)
            holdings · transactions · price_snapshots
            portfolio_snapshots · alert_events
                                ▲   │
   market data (per symbol) ────┘   ▼
   marketdata/service.py       analytics/ (portfolio, indicators, history)
   ├ yfinance (equity/ETF)       ├ P&L, allocation, totals in base GBP
   ├ coingecko (crypto)          ├ RSI, SMA, 200d MA cross
   ├ alphavantage (fallback)     └ value-over-time snapshots
   └ fx.py → frankfurter→yf→…             │
                                          ▼
                          alerts/ (rules → throttle → delivery)
                          price · technical · portfolio · drift
                          debounce + quiet hours
                          console / desktop / email
                                          │
                                          ▼
                              scheduler.py (APScheduler)
                          run_refresh_cycle every N seconds
                                          │
                                          ▼
                                  app.py (Streamlit UI)
```

## How holdings get in
Primary: **import a Revolut CSV** (trading or crypto statement). The importer
(`importers/csv_import.py`) fuzzy-maps columns (tolerant of schema drift), skips cash
movements, and derives missing price/qty from totals. Positions are rebuilt from the
**transaction ledger** using an **average-cost (UK S.104-style) pool**
(`importers/manual.py:rebuild_positions`). Companion: **manual add/edit** in the UI.

## How prices refresh
`marketdata/service.MarketDataService` orchestrates providers per asset type
(crypto→CoinGecko first; equity→yfinance first), with an in-memory **quote cache**
(respects rate limits), **staleness** marking, **provider fallback**, and
**unmatched-ticker** tracking. Every provider call is defensive (returns `None`, never
raises). FX to the base currency uses `fx.FXConverter` (frankfurter → yfinance →
exchangerate.host), handling the **GBp/pence** quirk. A global socket timeout bounds
any single network hang. Polling cadence is `refresh_interval_seconds` (default 60s)
via APScheduler; the dashboard can also refresh on demand.

## How alerts are evaluated and delivered
`alerts/rules.py` is **pure** (data in → candidate alerts out): price moves,
whole-book move, allocation drift, RSI overbought/oversold, 200-day MA golden/death
cross. `alerts/throttle.py` enforces **quiet hours** and a **per-(kind,symbol)
debounce** against the `alert_events` table (anti-fatigue). `alerts/delivery.py`
fans out to **console + desktop (plyer) + optional SMTP email**, each fail-soft.
`alerts/engine.py` ties evaluate→throttle→deliver→persist and carries cross-run state
(previous book value, baseline weights).

## Optional signals layer
`signals/` is **isolated and OFF by default** (`config.yaml: signals.enabled: false`).
Mechanical long/flat strategies (SMA crossover, RSI reversion) with **no look-ahead**,
plus a **backtest harness** (`signals/backtest.py`) reporting return vs buy&hold,
Sharpe, max drawdown, trades, win-rate. Every output carries the single-source
**not-financial-advice** disclaimer. It **never auto-trades**.

## Where secrets live
Only in `.env` (gitignored). `config.Secrets.from_env()` is the **only** reader; no
secret is ever written to disk or logs. `data/` (the SQLite DB + imported CSVs) is
gitignored — financial data stays local. The only data leaving the machine is **ticker
symbols** sent to public market-data/FX APIs (never holdings, quantities, or P&L).

## Persistence & resilience
SQLite means holdings, transactions, price history, portfolio history, and alert
history **survive restarts**. `init_db()` is idempotent. Bad cycles are caught so the
scheduler loop keeps running; provider/FX outages degrade gracefully (positions show
at cost / are flagged unpriced).
