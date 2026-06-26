"""Tests for CSV parsing, position building (average-cost), and manual CRUD."""
from revdash.importers.csv_import import parse_csv
from revdash.importers.manual import (delete_holding, import_csv_and_rebuild,
                                     list_holdings, upsert_holding)


def test_parse_trading_csv_maps_columns(trading_csv):
    res = parse_csv(trading_csv)
    assert res.column_map["symbol"] == "Ticker"
    assert res.column_map["side"] == "Type"
    # 7 rows: 3 AAPL (2 buy 1 sell) + 1 VUSA buy + 1 TSLA buy + 1 dividend = 6 kept,
    # cash top-up (no symbol / transfer) skipped.
    sides = [t.side for t in res.transactions]
    assert sides.count("buy") == 4
    assert sides.count("sell") == 1
    assert "transfer" not in sides
    assert any(t.symbol == "VUSA.L" and t.currency == "GBP" for t in res.transactions)


def test_crypto_detected(crypto_csv):
    res = parse_csv(crypto_csv)
    assert all(t.asset_type == "crypto" for t in res.transactions)
    assert {t.symbol for t in res.transactions} == {"BTC", "ETH"}


def test_positions_average_cost(trading_csv, engine):
    import_csv_and_rebuild(trading_csv, engine=engine)
    holdings = {h.symbol: h for h in list_holdings(engine)}
    # AAPL: bought 10@185.5 + 5@190 = 15 units, cost 2805; sold 4 at avg 187.
    # remaining 11 units, avg_cost still 187.0 (avg-cost method).
    aapl = holdings["AAPL"]
    assert abs(aapl.quantity - 11.0) < 1e-6
    assert abs(aapl.avg_cost - 187.0) < 1e-6
    assert "TSLA" in holdings and "VUSA.L" in holdings


def test_crypto_positions(crypto_csv, engine):
    import_csv_and_rebuild(crypto_csv, engine=engine)
    holdings = {h.symbol: h for h in list_holdings(engine)}
    # BTC: 0.05@38000 + 0.02@52000 = 0.07 units, cost 2940 -> avg 42000
    btc = holdings["BTC"]
    assert abs(btc.quantity - 0.07) < 1e-9
    assert abs(btc.avg_cost - 42000.0) < 1e-6
    # ETH: bought 1.5@2500 = 3750; sold 0.5 -> 1.0 left, avg 2500
    eth = holdings["ETH"]
    assert abs(eth.quantity - 1.0) < 1e-9
    assert abs(eth.avg_cost - 2500.0) < 1e-6


def test_manual_crud(engine):
    upsert_holding(symbol="msft", quantity=8, avg_cost=300, asset_type="equity",
                  cost_currency="USD", engine=engine)
    holdings = list_holdings(engine)
    assert len(holdings) == 1 and holdings[0].symbol == "MSFT"
    # update
    upsert_holding(symbol="MSFT", quantity=12, avg_cost=310, cost_currency="USD",
                  engine=engine)
    assert list_holdings(engine)[0].quantity == 12
    assert delete_holding("MSFT", engine=engine) is True
    assert list_holdings(engine) == []


def test_malformed_csv_is_graceful():
    res = parse_csv("foo,bar\n1,2\n")
    assert res.transactions == []
    assert res.warnings  # reported, not crashed
