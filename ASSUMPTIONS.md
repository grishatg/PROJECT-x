# ASSUMPTIONS.md

Reasonable assumptions made during this autonomous build. Each is reversible via
config or code.

## Data input
1. **Holdings arrive via Revolut CSV export + manual entry.** No official Revolut
   retail investment API exists (see RESEARCH.md), and open-banking aggregators don't
   expose investment positions, so account auto-sync is intentionally not built.
2. **Revolut CSV schema drifts**, so the importer fuzzy-matches columns rather than
   hard-coding one layout. Sample shapes are in `tests/data/`. If your export has
   unusual headers, the importer reports unmapped columns instead of guessing wrong.
3. **Cost basis uses the average-cost (UK Section-104-style) pooling method.** This is
   the sensible UK default. CGT/dividend tax treatment is **flagged, not computed**.

## Market data
4. **"Real-time" means near-real-time polling** (default 60s, configurable). Free data
   sources are delayed/rate-limited, not tick-level. This is adequate for a personal
   tracker and keeps within free-tier limits.
5. **Default provider order:** crypto→CoinGecko then yfinance; equity/ETF→yfinance then
   Alpha Vantage. FX→frankfurter then yfinance then exchangerate.host. All editable in
   `config.yaml`.
6. **The app runs with no API keys.** Alpha Vantage (fallback) and email are optional;
   absent keys simply disable those features, never break the app.
7. **LSE instruments quoted in pence (GBp/GBX)** are normalised to GBP (÷100). Most
   `.L` tickers quote in pence; if a specific holding quotes in actual GBP, set its
   quote currency accordingly via manual entry.

## Currency
8. **Base currency is GBP** (configurable). Non-GBP holdings are converted via live FX.
   A position's price (quote currency) and cost (cost currency) are each converted to
   base independently, so mixed-currency books are correct.

## Alerts
9. **Sensible default thresholds:** price ±5%, book ±5%, allocation drift 10pp,
   RSI 30/70, 200-day MA, 60-minute debounce, quiet hours 22:00–07:00. All in
   `config.yaml`.
10. **Default delivery is console + desktop notification.** Email is off until SMTP_*
    is set in `.env` *and* enabled in config.
11. **"Up/down X%" for a position uses the provider-reported day change**; the
    whole-book move compares against the previous evaluation. Allocation drift is vs
    the first-observed weight in the running session/state.

## Signals
12. **The signals layer is OFF by default and never auto-trades.** It is research-only,
    backtested, and labelled not-financial-advice everywhere it appears.

## Environment
13. **Target is local Windows 11**, but the code is OS-agnostic (developed/verified on
    Linux). Desktop notifications degrade silently where `plyer` has no backend.
14. **This build's sandbox could not reach Yahoo Finance** (a TLS/proxy limitation), so
    live verification used CoinGecko (crypto) + frankfurter (FX), which exercise the
    same code paths. On a normal Windows machine, yfinance equity quotes work; the
    fallback design means even if Yahoo is down, the app stays up.
