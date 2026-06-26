# RESEARCH.md — Feasibility & Data-Source Research

_Last updated: 2026-06-26. Where a claim can change, verify before relying on it._

## 1. Does Revolut expose an official API for retail investment/trading accounts?

**No official retail investment/trading API exists.** Revolut publishes developer
APIs only for **business** and **merchant** use cases:

- **Revolut Business API** — for Revolut Business accounts: payments, counterparties,
  cash accounts, transactions. It does **not** expose a retail customer's stock/ETF/
  crypto investment **positions**. (developer.revolut.com → Business API.)
- **Revolut Merchant API** — payment acceptance for merchants. Unrelated to holdings.

There is **no documented endpoint** for an individual retail customer to
programmatically read their trading (stocks/ETFs) or crypto holdings. This matches
the broad consensus across community forums and GitHub as of 2026.

➡️ **Conclusion:** treat Revolut as having **no official holdings API**. Do not build
the product on a Revolut account-sync assumption.

## 2. Getting holdings in — all viable routes

| Route | Exposes investment positions? | Verdict |
|---|---|---|
| **(a) CSV / statement export from the Revolut app** | **Yes** — the trading account statement and crypto statement list instruments, quantities, prices, dates | ✅ **PRIMARY** — official, ToS-safe, reliable |
| **(b) Manual entry** | Yes (user-entered) | ✅ **PRIMARY companion** — for assets without a clean export row |
| **(c) Open-banking aggregators (TrueLayer, Plaid, …)** | **No** — UK open banking (and these aggregators) surface **cash account** balances/transactions, not investment holdings; Revolut investment positions are out of scope | ❌ Not usable for holdings |
| **(d) Unofficial / reverse-engineered Revolut endpoints** | Sometimes (community projects) | ⚠️ **Avoid as primary** — fragile, breaks on app changes, needs credentials/2FA, breaches ToS |

➡️ **Chosen route: CSV/statement import (primary) + manual entry (companion).**
A tolerant importer (`revdash/importers/csv_import.py`) fuzzy-matches columns so it
survives Revolut's periodic schema changes; cash movements are ignored, and positions
are pooled with an average-cost (UK Section-104-style) method.

## 3. Live market-data sources (UK-accessible stocks, ETFs, crypto)

| Source | Coverage | Free-tier limit | FX? | History? | Notes |
|---|---|---|---|---|---|
| **yfinance (Yahoo)** | US + LSE `.L` + EU equities/ETFs, crypto (`BTC-USD`), FX (`USDGBP=X`) | No hard key; unofficial scrape | ✅ via `=X` pairs | ✅ | Broadest free coverage; **unofficial, can break** → wrap defensively |
| **CoinGecko** | Crypto only, very broad | ~10–30 calls/min, no key | indirectly (vs_currency) | ✅ | **Best free crypto source** |
| **Alpha Vantage** | US + some intl equities | ~25 req/day (free key) | ✅ (FX_DAILY) | ✅ | Good **fallback**; daily cap too low to be primary |
| **Finnhub** | US strong, intl partial | 60 calls/min (free key) | partial | ✅ | Viable alt fallback |
| **Twelve Data** | Broad incl. LSE | 8 calls/min, 800/day (free) | ✅ | ✅ | Viable alt; lower daily cap |
| **frankfurter.app** | **FX only** (ECB fiat rates) | no key, generous | ✅ | ✅ | **Best free FX**, used as primary FX |

➡️ **Chosen:**
- **Equities/ETFs:** `yfinance` **primary**, **Alpha Vantage** fallback (inert without a key).
- **Crypto:** **CoinGecko** primary, `yfinance` fallback.
- **FX (USD/EUR→GBP):** **frankfurter.app** primary (a dedicated FX API beats scraping
  a quote provider), `yfinance` `=X` then exchangerate.host as fallbacks.
- **Indicators:** the pure-Python **`ta`** library — installs cleanly on Windows 11
  (no TA-Lib C-compilation pain).

Justification: this stack is free, needs **no API key to run**, gives the broadest
asset + FX + history coverage, and degrades gracefully (every provider returns `None`
rather than raising, so one outage can't take the app down).

## 4. Existing open-source projects (reference, not forked)

| Project | ~Stars | Stack | License | Verdict |
|---|---|---|---|---|
| **Ghostfolio** | ~5k+ | TypeScript / Angular / Nest | AGPL-3.0 | Reference-only — great portfolio concepts, but heavy JS stack + AGPL |
| **Portfolio Performance** | ~4k+ | Java desktop | EPL | Reference-only — desktop app, different language |
| **maybe-finance** | ~30k+ | Ruby on Rails | AGPL-3.0 | Reference-only — personal-finance focus, not Python/local-dashboard |
| **OpenBB** | ~30k+ | Python | various | Reference for data-provider patterns; far larger scope |

➡️ **Build from scratch in Python.** Rationale: the brief wants a *local*, *Windows-
friendly*, *Revolut-CSV-first* dashboard with a specific alert + signals design.
None of the above is a clean fork target (language/license/scope mismatch), and a
focused ~1.5k-line Python app is simpler to run, audit, and extend than forking and
stripping a large product. We borrow ideas (cost-basis pooling, allocation views,
backtest reporting), not code.

## 5. Recommendation

Build from scratch: **Python + Streamlit + SQLite**, holdings via **Revolut CSV +
manual entry**, prices via **yfinance/CoinGecko (+ Alpha Vantage fallback)**, FX via
**frankfurter.app**, indicators via **`ta`**, alerts with throttling, and an optional
**OFF-by-default** backtested signals layer. This is the most reliable, official,
low-cost, ToS-safe path that meets every requirement in the brief.
