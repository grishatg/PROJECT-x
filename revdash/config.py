"""Configuration loading: merges config.yaml (user settings) with .env (secrets).

Secrets are ONLY ever read from environment / .env and never written back out.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time as dtime
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Project root = parent of the `revdash` package directory.
ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "revdash.sqlite"

# Load .env once on import (no-op if the file is absent).
load_dotenv(ROOT / ".env")


def _parse_hhmm(value: str) -> dtime:
    hh, mm = str(value).split(":")
    return dtime(int(hh), int(mm))


@dataclass
class Secrets:
    """Values sourced exclusively from environment / .env — never persisted."""

    alphavantage_api_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    alert_email_to: str | None = None
    debug: bool = False

    @classmethod
    def from_env(cls) -> "Secrets":
        def _g(name: str) -> str | None:
            v = os.getenv(name)
            return v.strip() if v and v.strip() else None

        return cls(
            alphavantage_api_key=_g("ALPHAVANTAGE_API_KEY"),
            smtp_host=_g("SMTP_HOST"),
            smtp_port=int(_g("SMTP_PORT") or 587),
            smtp_user=_g("SMTP_USER"),
            smtp_password=_g("SMTP_PASSWORD"),
            smtp_from=_g("SMTP_FROM"),
            alert_email_to=_g("ALERT_EMAIL_TO"),
            debug=(_g("REVDASH_DEBUG") in {"1", "true", "True"}),
        )

    @property
    def email_configured(self) -> bool:
        return all([self.smtp_host, self.smtp_user, self.smtp_password,
                    self.smtp_from, self.alert_email_to])


@dataclass
class Settings:
    """User-facing settings from config.yaml plus resolved secrets."""

    base_currency: str = "GBP"
    refresh_interval_seconds: int = 60
    raw: dict[str, Any] = field(default_factory=dict)
    secrets: Secrets = field(default_factory=Secrets)

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or CONFIG_PATH
        raw: dict[str, Any] = {}
        if path.exists():
            with open(path, "r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
        return cls(
            base_currency=str(raw.get("base_currency", "GBP")).upper(),
            refresh_interval_seconds=int(raw.get("refresh_interval_seconds", 60)),
            raw=raw,
            secrets=Secrets.from_env(),
        )

    # --- convenience accessors into the raw tree ---
    @property
    def market_data(self) -> dict[str, Any]:
        return self.raw.get("market_data", {}) or {}

    @property
    def alerts(self) -> dict[str, Any]:
        return self.raw.get("alerts", {}) or {}

    @property
    def signals_enabled(self) -> bool:
        return bool((self.raw.get("signals", {}) or {}).get("enabled", False))

    def in_quiet_hours(self, now: dtime) -> bool:
        qh = (self.alerts.get("quiet_hours", {}) or {})
        if not qh.get("enabled"):
            return False
        start = _parse_hhmm(qh.get("start", "22:00"))
        end = _parse_hhmm(qh.get("end", "07:00"))
        if start <= end:
            return start <= now <= end
        # Window wraps midnight (e.g. 22:00 -> 07:00).
        return now >= start or now <= end


def ensure_data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR
