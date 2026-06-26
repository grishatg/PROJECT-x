"""Headless runner: poll prices and fire alerts on a schedule, no dashboard.

Useful to leave running in the background (e.g. a startup task) for alerts only.

    python run.py            # run the scheduler loop until Ctrl-C
    python run.py --once     # run a single refresh cycle and exit
"""
from __future__ import annotations

import argparse
import socket
import time

socket.setdefaulttimeout(8)

from revdash.alerts.engine import AlertEngine
from revdash.config import Settings
from revdash.db import init_db
from revdash.marketdata.service import MarketDataService
from revdash.scheduler import run_refresh_cycle, start_scheduler


def main() -> None:
    ap = argparse.ArgumentParser(description="RevDash headless alert runner")
    ap.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = ap.parse_args()

    init_db()
    settings = Settings.load()
    svc = MarketDataService.build(settings)
    alerts = AlertEngine.build(settings)

    if args.once:
        result = run_refresh_cycle(settings, svc, alerts)
        pv = result.portfolio
        print(f"Portfolio value: {pv.total_value:,.2f} {pv.base_currency} | "
              f"P&L {pv.unrealised_pnl:,.2f} "
              f"({pv.pnl_pct:+.2f}% )" if pv.pnl_pct is not None else "")
        print(f"Alerts fired: {len(result.alerts)}")
        return

    print(f"RevDash running. Refresh every {settings.refresh_interval_seconds}s. "
          "Ctrl-C to stop.")
    sched = start_scheduler(settings, svc, alerts)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        sched.shutdown()
        print("Stopped.")


if __name__ == "__main__":
    main()
