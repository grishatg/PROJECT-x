"""Shared pytest fixtures: an isolated temp SQLite engine per test."""
import os
import tempfile

import pytest

from revdash.db import init_db

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


@pytest.fixture()
def engine():
    path = os.path.join(tempfile.mkdtemp(), "test.sqlite")
    eng = init_db(path)
    yield eng
    eng.dispose()


@pytest.fixture()
def trading_csv():
    with open(os.path.join(DATA_DIR, "revolut_trading_sample.csv"), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture()
def crypto_csv():
    with open(os.path.join(DATA_DIR, "revolut_crypto_sample.csv"), encoding="utf-8") as fh:
        return fh.read()
