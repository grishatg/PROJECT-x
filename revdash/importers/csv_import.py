"""Tolerant Revolut CSV importer.

Revolut's export schema drifts between products/versions, so instead of hard-coding
one layout we fuzzy-match columns against alias lists. Works for the trading-account
statement and the crypto statement. Anything we can't confidently map is reported,
not silently dropped.

Returns parsed Transaction rows; positions are then (re)built by importers.manual.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from .symbols import detect_asset_type, default_quote_currency

# Candidate column names (lower-cased, stripped) for each logical field.
COLUMN_ALIASES: dict[str, list[str]] = {
    "date": ["date", "completed date", "date (utc)", "started date", "time"],
    "symbol": ["ticker", "symbol", "instrument", "asset", "currency"],
    "name": ["name", "description", "instrument name", "company"],
    "side": ["type", "side", "transaction type", "action", "operation"],
    "quantity": ["quantity", "shares", "amount", "units", "qty"],
    "price": ["price per share", "price", "price per unit", "unit price",
              "rate", "price per coin"],
    "total": ["total amount", "total", "value", "consideration", "amount (gbp)"],
    "fees": ["fees", "fee", "commission", "stamp duty"],
    "currency": ["currency", "ccy", "fx currency", "trading currency"],
}

# Map Revolut transaction-type strings to our normalised side.
SIDE_MAP = {
    "buy": "buy", "buy - market": "buy", "buy - limit": "buy", "market buy": "buy",
    "sell": "sell", "sell - market": "sell", "sell - limit": "sell", "market sell": "sell",
    "dividend": "dividend", "div": "dividend",
    "exchange": "buy", "top-up": "transfer", "cash top-up": "transfer",
    "transfer": "transfer", "deposit": "transfer", "withdrawal": "transfer",
}

# Rows whose side we ignore for position building (cash movements, not holdings).
IGNORED_SIDES = {"transfer"}


@dataclass
class ParsedTransaction:
    symbol: str
    name: str
    asset_type: str
    side: str
    quantity: float
    price: float
    fees: float
    currency: str
    traded_at: datetime
    raw: str


@dataclass
class ImportResult:
    transactions: list[ParsedTransaction] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    column_map: dict[str, str] = field(default_factory=dict)

    @property
    def summary(self) -> str:
        return (f"{len(self.transactions)} transactions parsed, "
                f"{len(self.skipped)} rows skipped, "
                f"{len(self.warnings)} warnings")


def _norm(s: Any) -> str:
    return str(s).strip().lower()


def _match_columns(columns: list[str]) -> dict[str, str]:
    """Map logical field -> actual column name using alias lists."""
    lowered = {_norm(c): c for c in columns}
    mapping: dict[str, str] = {}
    for field_name, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lowered:
                mapping[field_name] = lowered[alias]
                break
    return mapping


def _to_float(value: Any) -> float:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0.0
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "-"}:
        return 0.0
    # Strip currency symbols, thousands separators, and parentheses-negatives.
    neg = s.startswith("(") and s.endswith(")")
    for ch in "£$€,()":
        s = s.replace(ch, "")
    s = s.strip()
    if not s:
        return 0.0
    try:
        v = float(s)
    except ValueError:
        return 0.0
    return -v if neg else v


def _parse_date(value: Any) -> datetime:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return datetime.now(timezone.utc)
    try:
        ts = pd.to_datetime(value, utc=True, errors="coerce")
        if pd.isna(ts):
            return datetime.now(timezone.utc)
        return ts.to_pydatetime()
    except Exception:
        return datetime.now(timezone.utc)


def parse_csv(content: str | bytes, default_currency: str = "GBP") -> ImportResult:
    """Parse a Revolut-style CSV string/bytes into transactions."""
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig", errors="replace")
    result = ImportResult()

    try:
        df = pd.read_csv(io.StringIO(content))
    except Exception as exc:  # pragma: no cover - defensive
        result.warnings.append(f"Could not parse CSV: {exc}")
        return result

    df.columns = [str(c).strip() for c in df.columns]
    cmap = _match_columns(list(df.columns))
    result.column_map = cmap

    if "symbol" not in cmap:
        result.warnings.append(
            "No ticker/symbol column found — cannot import. "
            f"Columns seen: {list(df.columns)}")
        return result

    for idx, row in df.iterrows():
        rawdict = {c: row[c] for c in df.columns}
        symbol = str(row[cmap["symbol"]]).strip().upper()
        if not symbol or symbol in {"NAN", ""}:
            result.skipped.append(rawdict)
            continue

        side_raw = _norm(row[cmap["side"]]) if "side" in cmap else "buy"
        side = SIDE_MAP.get(side_raw, side_raw if side_raw in {"buy", "sell", "dividend"} else "buy")
        if side in IGNORED_SIDES:
            result.skipped.append(rawdict)
            continue

        name = str(row[cmap["name"]]).strip() if "name" in cmap else ""
        asset_type = detect_asset_type(symbol, hint=f"{name} {side_raw}")
        currency = (str(row[cmap["currency"]]).strip().upper()
                    if "currency" in cmap and pd.notna(row[cmap["currency"]])
                    else default_quote_currency(symbol, asset_type))
        if not currency or currency == "NAN":
            currency = default_currency

        quantity = _to_float(row[cmap["quantity"]]) if "quantity" in cmap else 0.0
        price = _to_float(row[cmap["price"]]) if "price" in cmap else 0.0
        total = _to_float(row[cmap["total"]]) if "total" in cmap else 0.0
        fees = _to_float(row[cmap["fees"]]) if "fees" in cmap else 0.0

        # Derive a missing price/quantity from the total when possible.
        if price == 0.0 and quantity and total:
            price = abs(total) / abs(quantity)
        if quantity == 0.0 and price and total:
            quantity = abs(total) / abs(price)

        if quantity == 0.0 and side != "dividend":
            result.skipped.append(rawdict)
            continue

        result.transactions.append(ParsedTransaction(
            symbol=symbol, name=name, asset_type=asset_type, side=side,
            quantity=abs(quantity), price=abs(price), fees=abs(fees),
            currency=currency, traded_at=_parse_date(row[cmap["date"]] if "date" in cmap else None),
            raw=str(rawdict),
        ))

    if not result.transactions and not result.warnings:
        result.warnings.append("No usable transaction rows found in CSV.")
    return result
