"""Deterministic market maths and wording, with synthetic tickers and prices only."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

import pytest

from markets_data import BondOffer, DepositRate
from markets_rules import (
    WeeklyView, completed, daily_text, evaluate_alert, evaluate_bonds, evaluate_dip, render_weekly, trend,
)
from telegram_format import word_count
from test_telegram_voice import _ste_violations

LAST = date(2026, 11, 27)  # a Friday


def history(closes: list[float], last: date = LAST) -> list[tuple[date, float]]:
    """Weekday closes ending on ``last``, oldest first."""
    days, current = [], last
    while len(days) < len(closes):
        if current.weekday() < 5:
            days.append(current)
        current -= timedelta(days=1)
    return list(zip(reversed(days), closes))


def then(series: list[tuple[date, float]], *closes: float) -> list[tuple[date, float]]:
    """The series with more weekday closes after its last one."""
    extended, current = list(series), series[-1][0]
    for close in closes:
        current += timedelta(days=1)
        while current.weekday() >= 5:
            current += timedelta(days=1)
        extended.append((current, close))
    return extended


def test_distance_from_the_52_week_high_and_weekly_change_use_daily_closes() -> None:
    item = trend(history([100.0] * 250 + [200.0, 190.0, 185.0, 180.0, 175.0, 170.0]))
    assert item.close == 170.0
    assert item.below_high_pct == pytest.approx(15.0)
    assert item.week_pct == pytest.approx(-15.0)


def test_the_52_week_high_needs_most_of_a_year_and_ignores_older_closes() -> None:
    short = trend(history([100.0] * 150))
    assert short.below_high_pct is None and short.week_pct == pytest.approx(0.0)
    old_peak = trend(history([300.0] + [100.0] * 265))
    assert old_peak.below_high_pct == pytest.approx(0.0)


def test_weekly_change_needs_a_close_from_one_to_two_weeks_earlier() -> None:
    series = [(LAST - timedelta(days=30), 80.0), (LAST - timedelta(days=1), 90.0), (LAST, 100.0)]
    assert trend(series).week_pct is None


def test_a_session_that_has_not_closed_is_not_a_close() -> None:
    series = [(date(2026, 11, 27), 10.0), (date(2026, 11, 30), 11.0), (date(2026, 12, 1), 12.0)]
    morning = datetime(2026, 11, 30, 7, 30, tzinfo=timezone.utc)
    night = datetime(2026, 11, 30, 22, 30, tzinfo=timezone.utc)
    assert completed(series, morning) == series[:1]
    assert completed(series, night) == series[:2]


def test_price_alert_fires_once_and_rearms_only_after_the_price_moves_back_clearly() -> None:
    alert = {"id": "a" * 12, "symbol": "TESTA.US", "direction": "below", "level": 50.0}
    series = history([55.0, 54.0, 53.0])
    state, event = evaluate_alert(alert, None, series)
    assert event is None and state["armed"] is True

    fired = []
    for close in (49.5, 50.3, 49.0, 50.6, 49.9):
        series = then(series, close)
        state, event = evaluate_alert(alert, state, series)
        fired.append(event is not None)
    # 50.3 is within 1% of the level, so it does not re-arm. 50.6 does.
    assert fired == [True, False, False, False, True]
    assert state["armed"] is False and state["fired_close"] == 49.9


def test_a_new_alert_starts_at_the_last_close_not_at_old_history() -> None:
    alert = {"id": "b" * 12, "symbol": "TESTA.US", "direction": "above", "level": 60.0}
    state, event = evaluate_alert(alert, None, history([65.0, 55.0, 50.0]))
    assert event is None and state["armed"] is True


def test_missed_mornings_still_report_a_crossing_between_checks() -> None:
    alert = {"id": "c" * 12, "symbol": "TESTA.US", "direction": "below", "level": 50.0}
    series = history([55.0, 54.0])
    state, _ = evaluate_alert(alert, None, series)
    state, event = evaluate_alert(alert, state, then(series, 49.0, 51.0))
    assert event["close"] == 49.0
    assert state["armed"] is True


def test_dip_rule_reaches_at_15_percent_and_rearms_below_14_percent() -> None:
    series = history([100.0] * 255 + [85.1])
    state, event = evaluate_dip("TESTG.XETRA", None, series)
    assert event is None
    events = []
    for close in (85.0, 85.5, 86.1, 84.0):
        series = then(series, close)
        state, event = evaluate_dip("TESTG.XETRA", state, series)
        events.append(event)
    assert [event is not None for event in events] == [True, False, False, True]
    assert events[0]["below_pct"] == pytest.approx(15.0)
    fresh, _ = evaluate_dip("TESTH.XETRA", state, series[:-1])
    assert fresh["symbol"] == "TESTH.XETRA" and fresh["armed"] is True


def test_bond_rate_change_is_reported_once_for_a_new_recent_offer() -> None:
    offer_day = date(2026, 11, 25)
    offers = [BondOffer(12, 3.35, 3.25, offer_day), BondOffer(3, 2.8, 2.8, offer_day)]
    state, event = evaluate_bonds(None, offers, date(2026, 11, 26))
    assert event["changes"] == [(12, 3.35, 3.25)]
    assert evaluate_bonds(state, offers, date(2026, 11, 27))[1] is None
    unchanged = [BondOffer(12, 3.35, 3.35, date(2026, 12, 9))]
    assert evaluate_bonds(state, unchanged, date(2026, 12, 9))[1] is None
    assert evaluate_bonds(None, offers, date(2026, 12, 10))[1] is None


def test_bond_change_uses_the_saved_rate_when_the_source_has_no_previous_rate() -> None:
    offers = [BondOffer(12, 3.35, None, date(2026, 11, 25))]
    _, event = evaluate_bonds({"offer_date": "2026-10-28", "rates": {"12": 3.25}}, offers, date(2026, 11, 26))
    assert event["changes"] == [(12, 3.35, 3.25)]


def test_morning_note_is_neutral_and_short_even_when_many_rules_fire() -> None:
    dip = {"kind": "dip", "symbol": "TESTG.XETRA", "day": LAST, "below_pct": 15.24}
    alert = {"kind": "alert", "symbol": "TESTA.US", "direction": "below", "level": 50.0, "day": LAST, "close": 49.5}
    text = daily_text([dip, alert])
    assert text.startswith("Dip rule level reached: review your plan.")
    assert "15.2% below their 52-week high" in text
    assert "Price alert: TESTA.US closed at 49.50 on Fri 27 Nov. Your alert: below 50.00." in text
    bonds = {"kind": "bonds", "offer_date": LAST, "changes": [(months, 3.1, 3.0) for months in (3, 6, 12, 24, 36)]}
    crowded = daily_text([dip, bonds, *[alert] * 4])
    assert crowded == (
        "Dip rule level reached: review your plan. Savings bond rates changed. "
        "4 price alerts were reached. Details: /alerts and /markets."
    )
    assert daily_text([]) is None
    for note in (text, crowded, daily_text([bonds])):
        assert word_count(note) <= 35
        assert not re.search(r"\b(buy|sell|should|must)\b", note, re.IGNORECASE)


class AllowedHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.open: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        assert tag in {"b", "i"} and not attrs
        self.open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self.open.pop() == tag

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def view(**changes) -> WeeklyView:
    values = dict(
        global_symbol="TESTG.XETRA", global_trend=trend(history([100.0] * 255 + [84.0])),
        us_trend=None, deposit=DepositRate(2.5, date(2026, 9, 16), 2.25), next_meeting=date(2026, 12, 17),
        fx=trend([(date(2026, 11, 20), 1.099), (date(2026, 11, 27), 1.0957)]),
        bonds=[BondOffer(3, 2.8, 2.8, date(2026, 11, 25)), BondOffer(12, 3.35, 3.25, date(2026, 11, 25))],
        watch=[("TESTA.US", trend(history([50.0] * 256))), ("TESTB.XETRA", None)],
        alerts=[({"symbol": "TESTA.US", "direction": "below", "level": 45.0}, {"armed": True, "evaluated": "2026-11-27"})],
        missing=["S&P 500"], notes=[],
    )
    return WeeklyView(**{**values, **changes})


def visible(html: str) -> str:
    parsed = AllowedHTML()
    parsed.feed(html)
    assert not parsed.open
    return "".join(parsed.text)


def test_weekly_block_is_safe_html_and_names_sources_it_could_not_read() -> None:
    html = render_weekly(view())
    text = visible(html)
    assert "Information only, not advice. You decide and place every order." in text
    assert "Global stocks (TESTG.XETRA): 84.00 on Fri 27 Nov. Week -16.0%. 16.0% below its 52-week high." in text
    assert "Dip rule (15% below the 52-week high): level reached. Review your plan." in text
    assert "ECB deposit rate: 2.50% since Wed 16 Sep 2026 (was 2.25%)." in text
    assert "Next ECB rate decision: Thu 17 Dec 2026." in text
    assert "EUR/USD (ECB reference rate): 1.0957 on Fri 27 Nov. Week -0.3%." in text
    assert "Savings bonds, offer of Wed 25 Nov:\n\u2022 3 months 2.80%\n\u2022 12 months 3.35% (was 3.25%)" in text
    assert "TESTB.XETRA: no price data now." in text
    assert "TESTA.US below 45.00: waiting." in text
    assert "Not available now: S&P 500." in text
    assert "S&amp;P 500" in html and "S&P 500" not in html
    with_us = render_weekly(view(us_trend=trend(history([5000.0] * 256)), missing=[]))
    assert "S&amp;P 500: 5,000.00 on Fri 27 Nov." in with_us


def test_weekly_dip_status_follows_the_close_it_shows_and_every_line_stays_short() -> None:
    calm = visible(render_weekly(view(global_trend=trend(history([100.0] * 255 + [86.0])))))
    assert "Dip rule (15% below the 52-week high): not reached." in calm
    offers = [BondOffer(months, 3.1, 3.0, date(2026, 11, 25)) for months in (3, 6, 12, 24, 36, 60, 84, 120)]
    full = visible(render_weekly(view(bonds=offers, missing=["S&P 500", "EUR/USD", "next ECB decision"])))
    assert full.count("(was 3.00%)") == 8
    assert not _ste_violations(full), _ste_violations(full)
