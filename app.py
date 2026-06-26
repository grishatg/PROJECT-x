"""RevDash — local real-time Revolut investment dashboard (Streamlit entrypoint).

Run:  streamlit run app.py

Informational only. Not financial advice. Your holdings never leave this machine
except as ticker symbols sent to public market-data APIs.
"""
from __future__ import annotations

import socket
# Bound every network call so an unreachable data source fails fast instead of
# freezing the UI. (yfinance/requests honour the default socket timeout.)
socket.setdefaulttimeout(8)

from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st

from revdash.alerts.engine import AlertEngine
from revdash.analytics.history import load_history
from revdash.config import Settings, CONFIG_PATH
from revdash.db import init_db
from revdash.importers.csv_import import parse_csv
from revdash.importers.manual import (delete_holding, import_csv_and_rebuild,
                                     list_holdings, upsert_holding)
from revdash.marketdata.service import MarketDataService
from revdash.scheduler import run_refresh_cycle
from revdash.signals.backtest import run_backtest
from revdash.signals.disclaimer import DISCLAIMER
from revdash.signals.strategies import available_strategies

st.set_page_config(page_title="RevDash", page_icon="📈", layout="wide")


# --- singletons (survive Streamlit reruns) ----------------------------------
@st.cache_resource
def _bootstrap():
    init_db()
    settings = Settings.load()
    svc = MarketDataService.build(settings)
    engine_alerts = AlertEngine.build(settings)
    return settings, svc, engine_alerts


def _ccy(v, sym="£"):
    return f"{sym}{v:,.2f}" if v is not None else "—"


def main():
    settings, svc, alert_engine = _bootstrap()
    base = settings.base_currency
    sym = {"GBP": "£", "USD": "$", "EUR": "€"}.get(base, "")

    st.title("📈 RevDash — Revolut Investment Dashboard")
    st.caption(f"Base currency: {base} · {DISCLAIMER}")

    # ---------------- Sidebar ----------------
    with st.sidebar:
        st.header("Holdings")
        up = st.file_uploader("Import Revolut CSV (trading or crypto statement)",
                              type=["csv"])
        if up is not None:
            content = up.read()
            res = parse_csv(content)
            if res.transactions:
                _, n = import_csv_and_rebuild(content, parse_result=res)
                st.success(f"Imported {n} transactions → positions rebuilt.")
            else:
                st.error("No usable rows. " + " ".join(res.warnings))

        with st.expander("➕ Add / edit holding manually"):
            with st.form("manual_add", clear_on_submit=True):
                msym = st.text_input("Symbol (e.g. AAPL, VUSA.L, BTC)")
                col1, col2 = st.columns(2)
                qty = col1.number_input("Quantity", min_value=0.0, value=0.0, step=1.0,
                                        format="%.6f")
                cost = col2.number_input("Avg cost / unit", min_value=0.0, value=0.0)
                atype = col1.selectbox("Asset type", ["equity", "etf", "crypto"])
                ccy = col2.selectbox("Cost currency", ["GBP", "USD", "EUR"])
                if st.form_submit_button("Save") and msym and qty > 0:
                    upsert_holding(symbol=msym, quantity=qty, avg_cost=cost,
                                  asset_type=atype, cost_currency=ccy)
                    st.success(f"Saved {msym.upper()}")

        st.divider()
        st.header("Controls")
        if st.button("🔄 Refresh prices & alerts now", use_container_width=True):
            with st.spinner("Fetching live prices…"):
                st.session_state["cycle"] = run_refresh_cycle(
                    settings, svc, alert_engine, with_indicators=True)
            st.session_state["last_refresh"] = datetime.now(timezone.utc)

        auto = st.checkbox("🔴 Auto-refresh (live)",
                           value=st.session_state.get("auto_refresh", False),
                           help="Re-polls prices and evaluates alerts on the "
                                "configured interval.")
        st.session_state["auto_refresh"] = auto
        interval = max(15, int(settings.refresh_interval_seconds))

        @st.fragment(run_every=interval if auto else None)
        def _auto_refresh():
            if st.session_state.get("auto_refresh"):
                st.session_state["cycle"] = run_refresh_cycle(
                    settings, svc, alert_engine, with_indicators=True)
                st.session_state["last_refresh"] = datetime.now(timezone.utc)
                st.rerun()  # full rerun so every panel reflects the new cycle
        _auto_refresh()

        lr = st.session_state.get("last_refresh")
        st.caption(f"Last refresh: {lr.strftime('%H:%M:%S UTC') if lr else 'never'} "
                   f"· auto-refresh {'ON' if auto else 'off'} ({interval}s)")
        st.caption(f"Settings file: `{CONFIG_PATH.name}` · refresh "
                   f"{settings.refresh_interval_seconds}s")

    holdings = list_holdings()
    if not holdings:
        st.info("No holdings yet. Import a Revolut CSV or add a holding manually "
                "in the sidebar to get started.")
        _render_signals_tab(svc, settings, holdings_present=False)
        return

    # Use last cycle if present, else compute a light one (no indicators) on load.
    cycle = st.session_state.get("cycle")
    if cycle is None:
        with st.spinner("Loading prices…"):
            cycle = run_refresh_cycle(settings, svc, alert_engine,
                                      with_indicators=False)
        st.session_state["cycle"] = cycle
    pv = cycle.portfolio

    tab_over, tab_hold, tab_alert, tab_sig = st.tabs(
        ["Overview", "Holdings", "Alerts", "Signals (off)"])

    # ---------------- Overview ----------------
    with tab_over:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total value", _ccy(pv.total_value, sym))
        c2.metric("Total cost", _ccy(pv.total_cost, sym))
        pnl_str = _ccy(pv.unrealised_pnl, sym)
        c3.metric("Unrealised P&L", pnl_str,
                  delta=f"{pv.pnl_pct:+.2f}%" if pv.pnl_pct is not None else None)
        c4.metric("Positions", str(len(pv.positions)))

        if pv.unpriced_symbols:
            st.warning("No live price for: " + ", ".join(pv.unpriced_symbols)
                       + " — shown at cost / excluded from value.")

        cc1, cc2 = st.columns(2)
        with cc1:
            st.subheader("Allocation by asset type")
            alloc = pv.allocation
            if alloc:
                fig = px.pie(values=list(alloc.values()), names=list(alloc.keys()),
                             hole=0.45)
                fig.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=320)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.caption("Allocation appears once positions are priced.")
        with cc2:
            st.subheader("Allocation by position")
            rows = [(p.symbol, p.market_value) for p in pv.positions if p.market_value]
            if rows:
                fig2 = px.pie(values=[r[1] for r in rows], names=[r[0] for r in rows],
                              hole=0.45)
                fig2.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=320)
                st.plotly_chart(fig2, use_container_width=True)

        st.subheader("Portfolio value over time")
        hist = load_history()
        if len(hist) >= 2:
            hist = hist.set_index("captured_at")[["total_value", "total_cost"]]
            st.line_chart(hist)
        else:
            st.caption("History builds up as the app runs / refreshes. "
                       "Come back after a few refreshes.")

    # ---------------- Holdings ----------------
    with tab_hold:
        st.subheader("Positions")
        df = _positions_df(pv, base)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption("Prices may be delayed; LSE instruments quoted in pence (GBp) are "
                   "normalised to GBP. CGT/dividend tax treatment is NOT computed — "
                   "track cost basis accordingly.")
        delcol1, delcol2 = st.columns([3, 1])
        target = delcol1.selectbox("Remove a holding", [""] + [p.symbol for p in pv.positions])
        if delcol2.button("Delete") and target:
            delete_holding(target)
            st.session_state.pop("cycle", None)
            st.rerun()

    # ---------------- Alerts ----------------
    with tab_alert:
        _render_alerts_tab(cycle, settings)

    # ---------------- Signals ----------------
    with tab_sig:
        _render_signals_tab(svc, settings, holdings_present=True)


def _positions_df(pv, base) -> pd.DataFrame:
    data = []
    for p in pv.positions:
        data.append({
            "Symbol": p.symbol, "Type": p.asset_type, "Qty": round(p.quantity, 6),
            f"Price ({base})": round(p.price_base, 2) if p.price_base else None,
            f"Value ({base})": round(p.market_value, 2) if p.market_value else None,
            f"Cost ({base})": round(p.cost_basis, 2),
            "P&L": round(p.unrealised_pnl, 2) if p.unrealised_pnl is not None else None,
            "P&L %": round(p.pnl_pct, 2) if p.pnl_pct is not None else None,
            "Day %": round(p.day_change_pct, 2) if p.day_change_pct is not None else None,
            "Weight %": round(p.weight_pct, 1) if p.weight_pct is not None else None,
        })
    return pd.DataFrame(data)


def _render_alerts_tab(cycle, settings):
    st.subheader("Alerts this session")
    qh = settings.alerts.get("quiet_hours", {})
    st.caption(f"Thresholds — price ±{settings.alerts.get('price_move_pct')}%, "
               f"book ±{settings.alerts.get('portfolio_move_pct')}%, "
               f"debounce {settings.alerts.get('min_minutes_between_repeats')}m, "
               f"quiet hours {qh.get('start')}–{qh.get('end')} "
               f"({'on' if qh.get('enabled') else 'off'}). Edit in config.yaml.")
    fired = cycle.alerts if cycle else []
    if fired:
        for a in fired:
            (st.warning if a.severity == "warning" else st.info)(f"**{a.kind}** · {a.message}")
    else:
        st.success("No alerts fired in the latest cycle.")

    from revdash.db import session_scope
    from revdash.models import AlertEvent
    with session_scope() as s:
        recent = (s.query(AlertEvent).order_by(AlertEvent.fired_at.desc()).limit(50).all())
        rows = [{"time": r.fired_at, "kind": r.kind, "symbol": r.symbol,
                 "severity": r.severity, "message": r.message} for r in recent]
    if rows:
        st.subheader("Recent alert history")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def _render_signals_tab(svc, settings, holdings_present):
    st.subheader("Signals layer")
    st.error(DISCLAIMER)
    enabled = settings.signals_enabled
    st.write(f"Status: **{'ENABLED' if enabled else 'OFF (default)'}** "
             "— set `signals.enabled: true` in config.yaml to enable. "
             "Even when enabled, signals NEVER auto-trade.")
    if not holdings_present:
        st.caption("Add holdings to backtest a strategy against their price history.")
        return

    strats = {s.label: s for s in available_strategies()}
    holdings = list_holdings()
    csym = st.selectbox("Symbol", [h.symbol for h in holdings])
    slabel = st.selectbox("Strategy", list(strats.keys()))
    h = next(x for x in holdings if x.symbol == csym)
    if st.button("Run backtest"):
        with st.spinner("Fetching history & backtesting…"):
            hist = svc.get_history(h.symbol, h.asset_type, days=400)
            if hist is None or len(hist) < 60:
                st.error("Not enough price history available to backtest this symbol.")
            else:
                res = run_backtest(strats[slabel], hist, symbol=csym)
                if res:
                    d = res.to_dict()
                    d.pop("disclaimer", None)
                    st.json(d)
                    st.caption(res.disclaimer)


if __name__ == "__main__":
    main()
