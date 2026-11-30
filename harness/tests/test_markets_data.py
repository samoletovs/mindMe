"""Public market data adapters, offline: synthetic payloads in each source's format."""

from __future__ import annotations

import json
import traceback
from datetime import date

import httpx
import pytest

from markets_data import (
    BondOffer, DepositRate, MarketDataError, fetch_bond_offers, fetch_deposit_rate, fetch_eod,
    fetch_eurusd, fetch_policy_meetings,
)

TODAY = date(2026, 11, 30)
KEY = "synthetic-price-key-7f3a"


class FakeGet:
    def __init__(self, *results: object) -> None:
        self.results = list(results)
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, source: str, url: str, params: dict[str, str]) -> httpx.Response:
        self.calls.append((source, url, dict(params)))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def reply(status: int, body: object) -> httpx.Response:
    return httpx.Response(status, content=body if isinstance(body, bytes) else json.dumps(body).encode())


def test_eod_spends_one_request_for_a_year_of_closes() -> None:
    get = FakeGet(reply(200, [
        {"date": "2026-11-26", "close": 51.0},
        {"date": "2026-11-25", "close": 50.5},
        {"date": "2026-11-27", "close": None},
        {"date": "2026-11-27", "close": 51.2},
    ]))
    assert fetch_eod(get, "TESTA.US", KEY, TODAY) == [
        (date(2026, 11, 25), 50.5), (date(2026, 11, 26), 51.0), (date(2026, 11, 27), 51.2),
    ]
    assert get.calls == [("eod", "https://eodhd.com/api/eod/TESTA.US", {
        "api_token": KEY, "fmt": "json", "period": "d", "order": "a", "from": "2025-11-30",
    })]


@pytest.mark.parametrize(("response", "code"), [
    (reply(404, b"Ticker Not Found."), "symbol_not_found"),
    (reply(402, b"API Rate Limit Exceeded."), "price_source_limit"),
    (reply(429, b"Too many requests"), "price_source_limit"),
    (reply(401, b"Unauthenticated"), "price_source_denied"),
    (reply(503, b"Unavailable"), "source_unavailable"),
    (reply(200, []), "no_price_data"),
    (reply(200, {"error": "synthetic"}), "data_invalid"),
    (httpx.ConnectError(f"failed https://eodhd.com/api/eod/TESTA.US?api_token={KEY}"), "source_unavailable"),
])
def test_eod_failures_are_fixed_codes_that_never_carry_the_key(response: object, code: str) -> None:
    with pytest.raises(MarketDataError) as caught:
        fetch_eod(FakeGet(response), "TESTA.US", KEY, TODAY)
    assert str(caught.value) == code
    assert KEY not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize(("symbol", "key", "code"), [
    ("TESTA.US", "", "price_source_not_configured"),
    ("TESTA", KEY, "invalid_symbol"),
    ("../TESTA.US", KEY, "invalid_symbol"),
])
def test_eod_without_a_key_or_with_a_bad_symbol_sends_no_request(symbol: str, key: str, code: str) -> None:
    get = FakeGet()
    with pytest.raises(MarketDataError, match=code):
        fetch_eod(get, symbol, key, TODAY)
    assert get.calls == []


HEADER = "KEY,FREQ,REF_AREA,CURRENCY,PROVIDER_FM,INSTRUMENT_FM,PROVIDER_FM_ID,DATA_TYPE_FM,TIME_PERIOD,OBS_VALUE\n"


def test_ecb_rate_and_reference_rate_read_the_official_csv_format() -> None:
    get = FakeGet(
        reply(200, (HEADER
                    + "FM.B.U2.EUR.4F.KR.DFR.LEV,B,U2,EUR,4F,KR,DFR,LEV,2026-06-17,2.25\n"
                    + "FM.B.U2.EUR.4F.KR.DFR.LEV,B,U2,EUR,4F,KR,DFR,LEV,2026-09-16,2.5\n").encode()),
        reply(200, ("KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE\n"
                    "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-26,1.0975\n"
                    "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-27,1.0957\n").encode()),
    )
    assert fetch_deposit_rate(get) == DepositRate(2.5, date(2026, 9, 16), 2.25)
    assert fetch_eurusd(get) == [(date(2026, 11, 26), 1.0975), (date(2026, 11, 27), 1.0957)]
    assert [call[:2] for call in get.calls] == [
        ("ecb_rate", "https://data-api.ecb.europa.eu/service/data/FM/B.U2.EUR.4F.KR.DFR.LEV"),
        ("ecb_fx", "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A"),
    ]
    with pytest.raises(MarketDataError, match="data_invalid"):
        fetch_eurusd(FakeGet(reply(200, b"<html>maintenance</html>")))


def test_ecb_calendar_keeps_only_monetary_policy_decision_days() -> None:
    page = """<dl>
      <dt> 16/12/2026 </dt> <dd> Governing Council of the ECB: monetary policy meeting in Frankfurt (Day 1)<br> </dd>
      <dt> 17/12/2026 </dt> <dd> Governing Council of the ECB: monetary policy meeting in Frankfurt (Day 2),
        followed by press conference<br> </dd>
      <dt> 24/02/2027 </dt> <dd> Governing Council of the ECB: non-monetary policy meeting (virtual)<br> </dd>
      <dt> 25/02/2027 </dt> <dd> General Council meeting of the ECB in Frankfurt<br> </dd>
      <dt> 10/03/2027 </dt> <dd> Governing Council of the ECB: monetary policy meeting in Frankfurt<br> </dd>
      <dt> 11/03/2027 </dt> <dd> Governing Council of the ECB: monetary policy meeting, followed by press conference </dd>
    </dl>"""
    assert fetch_policy_meetings(FakeGet(reply(200, page.encode()))) == [date(2026, 12, 17), date(2027, 3, 11)]
    with pytest.raises(MarketDataError, match="data_invalid"):
        fetch_policy_meetings(FakeGet(reply(200, b"<html>redesigned page</html>")))


def test_savings_bond_offers_are_validated_and_sorted_by_term() -> None:
    offers = [
        {"interestRate": 3.35, "isin": "LVTEST000012", "period": 12, "offerDate": "2026-11-25",
         "emissionDate": "2026-12-01", "previousInterestRate": 3.25},
        {"interestRate": 2.8, "period": 3, "offerDate": "2026-11-25T00:00:00", "previousInterestRate": None},
    ]
    assert fetch_bond_offers(FakeGet(reply(200, offers))) == [
        BondOffer(3, 2.8, None, date(2026, 11, 25)), BondOffer(12, 3.35, 3.25, date(2026, 11, 25)),
    ]
    offers[0]["interestRate"] = "3.35"
    with pytest.raises(MarketDataError, match="data_invalid"):
        fetch_bond_offers(FakeGet(reply(200, offers)))
