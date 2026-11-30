"""Public market data adapters, with the HTTP request injected.

Every adapter takes ``get(source, url, params)`` and returns validated values, or
raises ``MarketDataError`` with a fixed code. Response text is data, never an
instruction. Nothing here logs, and no error carries a URL, an API key or a body:
the end-of-day source takes its key as a query parameter.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from html import unescape
from typing import Any

import httpx

EOD_URL = "https://eodhd.com/api/eod/{symbol}"
ECB_DATA_URL = "https://data-api.ecb.europa.eu/service/data/{flow}/{key}"
ECB_CALENDAR_URL = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"
BONDS_URL = "https://www.krajobligacijas.lv/api/offers/today"
# The free end-of-day plan has one year of history. A 52-week window needs all of it.
HISTORY_DAYS = 365
MAX_BODY_BYTES = 2_000_000
MAX_ROWS = 400
# Symbol format of the end-of-day source: TICKER.EXCHANGE, for example VWCE.XETRA.
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,14}\.[A-Z]{2,10}")
SOURCES = ("eod", "ecb_rate", "ecb_fx", "ecb_calendar", "lv_bonds")

Getter = Callable[[str, str, dict[str, str]], Any]
Series = list[tuple[date, float]]


class MarketDataError(RuntimeError):
    """A fixed snake_case code only."""


@dataclass(frozen=True)
class DepositRate:
    rate: float
    since: date
    previous: float | None


@dataclass(frozen=True)
class BondOffer:
    months: int
    rate: float
    previous: float | None
    offer_date: date


def _request(get: Getter, source: str, url: str, params: dict[str, str]) -> tuple[int, bytes]:
    try:
        response = get(source, url, params)
        status, body = response.status_code, response.content
    except httpx.HTTPError:
        # httpx errors can name the request URL, which holds the price source key.
        raise MarketDataError("source_unavailable") from None
    if type(status) is not int or not isinstance(body, bytes):
        raise MarketDataError("source_unavailable")
    if len(body) > MAX_BODY_BYTES:
        raise MarketDataError("data_invalid")
    return status, body


def _number(value: object, *, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and low <= number <= high else None


def _day(value: object) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value[:10]):
        raise MarketDataError("data_invalid")
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        raise MarketDataError("data_invalid") from None


def parse_eod(body: bytes) -> Series:
    """Daily closes, oldest first. Rows without a usable close are skipped."""
    try:
        rows = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise MarketDataError("data_invalid") from None
    if not isinstance(rows, list):
        raise MarketDataError("data_invalid")
    closes: dict[date, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise MarketDataError("data_invalid")
        close = _number(row.get("close"), low=1e-9, high=1e12)
        if close is not None:
            closes[_day(row.get("date"))] = close
    if not closes:
        raise MarketDataError("no_price_data")
    return sorted(closes.items())[-MAX_ROWS:]


def fetch_eod(get: Getter, symbol: str, api_key: str, today: date) -> Series:
    """One request (one call of the daily allowance) for up to a year of daily closes."""
    if not api_key:
        raise MarketDataError("price_source_not_configured")
    if not SYMBOL.fullmatch(symbol):
        raise MarketDataError("invalid_symbol")
    status, body = _request(get, "eod", EOD_URL.format(symbol=symbol), {
        "api_token": api_key, "fmt": "json", "period": "d", "order": "a",
        "from": (today - timedelta(days=HISTORY_DAYS)).isoformat(),
    })
    if status == 404:
        raise MarketDataError("symbol_not_found")
    if status in {402, 429}:
        raise MarketDataError("price_source_limit")
    if status in {401, 403}:
        raise MarketDataError("price_source_denied")
    if status != 200:
        raise MarketDataError("source_unavailable")
    return parse_eod(body)


def parse_ecb_csv(body: bytes) -> Series:
    """Observations from an ECB Data Portal ``csvdata`` response, oldest first."""
    try:
        reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error):
        raise MarketDataError("data_invalid") from None
    if not reader.fieldnames or not {"TIME_PERIOD", "OBS_VALUE"} <= set(reader.fieldnames):
        raise MarketDataError("data_invalid")
    values: dict[date, float] = {}
    for row in rows:
        if not row.get("OBS_VALUE"):
            continue
        try:
            value = float(row["OBS_VALUE"])
        except ValueError:
            raise MarketDataError("data_invalid") from None
        if not math.isfinite(value):
            raise MarketDataError("data_invalid")
        values[_day(row.get("TIME_PERIOD"))] = value
    if not values:
        raise MarketDataError("data_invalid")
    return sorted(values.items())


def _ecb_series(get: Getter, source: str, flow: str, key: str, count: int) -> Series:
    status, body = _request(get, source, ECB_DATA_URL.format(flow=flow, key=key), {
        "lastNObservations": str(count), "format": "csvdata", "detail": "dataonly",
    })
    if status != 200:
        raise MarketDataError("source_unavailable")
    return parse_ecb_csv(body)


def fetch_deposit_rate(get: Getter) -> DepositRate:
    """The ECB deposit facility rate. This series has one observation for each change."""
    changes = _ecb_series(get, "ecb_rate", "FM", "B.U2.EUR.4F.KR.DFR.LEV", 2)
    since, rate = changes[-1]
    if _number(rate, low=-10, high=50) is None:
        raise MarketDataError("data_invalid")
    return DepositRate(rate, since, changes[-2][1] if len(changes) > 1 else None)


def fetch_eurusd(get: Getter) -> Series:
    """ECB euro reference rates in US dollars (published once each TARGET working day)."""
    rates = _ecb_series(get, "ecb_fx", "EXR", "D.USD.EUR.SP00.A", 10)
    if any(_number(rate, low=0.01, high=100) is None for _, rate in rates):
        raise MarketDataError("data_invalid")
    return rates


_MEETING_ROW = re.compile(r"<dt>\s*(\d{2})/(\d{2})/(\d{4})\s*</dt>\s*<dd>(.*?)</dd>", re.IGNORECASE | re.DOTALL)


def parse_policy_meetings(text: str) -> list[date]:
    """Decision days from the ECB meeting calendar: the day with the press conference."""
    days = set()
    for day, month, year, description in _MEETING_ROW.findall(text):
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(description))).lower()
        # Every decision day is followed by a press conference. A first day is not always labelled.
        if "monetary policy meeting" not in plain or "non-monetary" in plain or "press conference" not in plain:
            continue
        try:
            days.add(date(int(year), int(month), int(day)))
        except ValueError:
            continue
    return sorted(days)


def fetch_policy_meetings(get: Getter) -> list[date]:
    status, body = _request(get, "ecb_calendar", ECB_CALENDAR_URL, {})
    if status != 200:
        raise MarketDataError("source_unavailable")
    days = parse_policy_meetings(body.decode("utf-8", errors="replace"))
    if not days:
        raise MarketDataError("data_invalid")
    return days


def parse_bond_offers(body: bytes) -> list[BondOffer]:
    """Latvian Treasury savings bond offers, shortest term first."""
    try:
        rows = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise MarketDataError("data_invalid") from None
    if not isinstance(rows, list) or not rows:
        raise MarketDataError("data_invalid")
    offers: dict[int, BondOffer] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise MarketDataError("data_invalid")
        months = row.get("period")
        rate = _number(row.get("interestRate"), low=-5, high=50)
        if type(months) is not int or not 1 <= months <= 600 or rate is None:
            raise MarketDataError("data_invalid")
        offers[months] = BondOffer(
            months, rate, _number(row.get("previousInterestRate"), low=-5, high=50), _day(row.get("offerDate")),
        )
    return sorted(offers.values(), key=lambda offer: offer.months)


def fetch_bond_offers(get: Getter) -> list[BondOffer]:
    status, body = _request(get, "lv_bonds", BONDS_URL, {})
    if status != 200:
        raise MarketDataError("source_unavailable")
    return parse_bond_offers(body)
