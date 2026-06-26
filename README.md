# RevDash — Local Revolut Investment Dashboard 📈

A **local, real-time** dashboard for tracking your Revolut investments (stocks/ETFs
**and** crypto) with live prices, P&L, allocation, portfolio history, and a
de-duplicated alert engine. Runs entirely on your machine — your holdings never leave
it except as ticker symbols sent to public market-data APIs.

> ⚠️ **Informational only — not financial advice.** The optional signals layer is
> OFF by default, never auto-trades, and is for research/education only.

---

## Features
- **Holdings in** via Revolut **CSV import** (trading or crypto statement) or **manual entry**.
- **Live/near-live prices** (yfinance + CoinGecko, Alpha Vantage fallback) with FX→GBP.
- **Real-time P&L**, total value, allocation (by type & position), value-over-time.
- **Alerts**: price ±X%, technical (RSI, 200-day MA cross), portfolio/book moves,
  allocation drift — with **debounce + quiet hours** to stop alert fatigue.
- **Pluggable delivery**: console + desktop notification + optional email.
- **Optional signals layer** (OFF by default): backtested rule-based strategies.
- **Survives restarts** — everything persists in local SQLite.

---

## Setup (Windows 11)

```powershell
# 1. Clone, then from the project folder:
python -m venv .venv
.\.venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) configure secrets — the app runs fine without this
copy .env.example .env
#   edit .env to add ALPHAVANTAGE_API_KEY (fallback) and/or SMTP_* (email alerts)

# 4. Launch the dashboard
streamlit run app.py
```

The dashboard opens at <http://localhost:8501>.

> macOS/Linux: same steps, but `source .venv/bin/activate`.

### Alerts without the UI (optional)
```powershell
python run.py            # background scheduler: polls prices, fires alerts
python run.py --once     # single cycle (handy for a scheduled task / cron)
```

---

## How to import holdings
1. In the Revolut app, export your **trading account statement** and/or **crypto
   statement** as **CSV**.
2. In RevDash's sidebar, use **Import Revolut CSV** and select the file.
3. The importer fuzzy-matches columns (tolerant of Revolut's schema changes), skips
   cash movements, and rebuilds positions using an **average-cost** basis.
4. For anything not in a CSV, use **➕ Add / edit holding manually**.

Symbols: use the market ticker (e.g. `AAPL`, `VUSA.L` for LSE, `BTC` for crypto).

---

## How to configure alerts
Edit **`config.yaml`** (no restart needed for the next refresh):

```yaml
alerts:
  price_move_pct: 5.0          # per-position daily move threshold
  portfolio_move_pct: 5.0      # whole-book move threshold
  allocation_drift_pct: 10.0   # allocation drift (percentage points)
  technical:
    rsi_overbought: 70
    rsi_oversold: 30
    ma_window: 200             # 200-day MA cross
  min_minutes_between_repeats: 60   # debounce (anti-fatigue)
  quiet_hours: { enabled: true, start: "22:00", end: "07:00" }
  delivery: { console: true, desktop: true, email: false }
```

Email also needs `SMTP_*` and `ALERT_EMAIL_TO` in `.env` **and** `delivery.email: true`.

---

## Data sources used
- **Equities/ETFs:** yfinance (primary), Alpha Vantage (fallback, needs free key).
- **Crypto:** CoinGecko (primary), yfinance (fallback).
- **FX (USD/EUR→GBP):** frankfurter.app (primary), yfinance, exchangerate.host.
- **Indicators:** the pure-Python `ta` library.

See **RESEARCH.md** for the full evaluation and why these were chosen.

---

## Known limitations
1. **No Revolut account auto-sync** — there is no official retail investment API, so
   holdings come from CSV/manual entry (the reliable, ToS-safe path). See RESEARCH.md.
2. **Near-real-time, not tick-level** — free data sources are delayed/rate-limited;
   default polling is 60s.
3. **yfinance is unofficial** (scrapes Yahoo) and can occasionally break; the app falls
   back and degrades gracefully, but for guaranteed equity data add an Alpha Vantage key.
4. **Tax not computed** — CGT/dividend treatment is flagged, not calculated; cost basis
   uses average-cost pooling.
5. **Ticker matching** — symbols must resolve on the data provider; unmatched tickers
   are flagged in the UI (fix via manual entry / correct symbol).

## How I'd extend it
- Add Finnhub/Twelve Data as additional equity fallbacks.
- Per-holding alert thresholds (not just global) and a UI settings editor.
- Realised-P&L and a basic UK CGT report from the transaction ledger.

---

## Project layout & tests
- Code in `revdash/`, entry points `app.py` (dashboard) and `run.py` (headless).
- `pytest` — 34 unit tests (import, market data, analytics, alerts, signals), all
  network-mocked so they run offline:

```powershell
pytest -q
```

See **ARCHITECTURE.md** for the design and **ASSUMPTIONS.md** for build assumptions.
