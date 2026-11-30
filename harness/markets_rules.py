"""Deterministic market maths and fixed Telegram wording: no I/O and no model.

A series holds daily closing prices, oldest first, not adjusted for dividends.
A rule fires once when it is reached. It re-arms only after the price moves back
clearly, so a price that stays near its level does not alert every morning.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from markets_data import BondOffer, DepositRate, Series
from telegram_format import escape, word_count

DIP_THRESHOLD_PCT = 15.0
DIP_REARM_PCT = 14.0
REARM_FRACTION = 0.01
WINDOW_DAYS = 364
MIN_WINDOW_DAYS = 300
WEEK_DAYS = 7
MAX_WEEK_GAP_DAYS = 14
LOOKBACK_DAYS = 10
NEW_OFFER_DAYS = 7
CLOSE_READY_HOUR_UTC = 22
DAILY_WORD_LIMIT = 35
RATE_EPSILON = 0.001


@dataclass(frozen=True)
class Trend:
    day: date
    close: float
    week_pct: float | None
    below_high_pct: float | None


def completed(series: Series, now: datetime) -> Series:
    """Closes of finished sessions only: a close dated today counts from 22:00 UTC."""
    moment = now.astimezone(timezone.utc)
    ready = moment.hour >= CLOSE_READY_HOUR_UTC
    return [(day, close) for day, close in series if day < moment.date() or (day == moment.date() and ready)]


def high_52w(series: Series) -> float | None:
    """The highest close in the 52 weeks to the last close, or None without enough history."""
    if not series:
        return None
    last = series[-1][0]
    if series[0][0] > last - timedelta(days=MIN_WINDOW_DAYS):
        return None
    start = last - timedelta(days=WINDOW_DAYS)
    return max(close for day, close in series if day >= start)


def below_high_pct(series: Series) -> float | None:
    """How far the last close is below the 52-week high, in percent (0 at the high)."""
    high = high_52w(series)
    return None if high is None else max(0.0, (1 - series[-1][1] / high) * 100)


def weekly_change_pct(series: Series) -> float | None:
    """Change from the last close at least one week earlier (at most two weeks earlier)."""
    if not series:
        return None
    last, close = series[-1]
    earlier = [
        value for day, value in series
        if last - timedelta(days=MAX_WEEK_GAP_DAYS) <= day <= last - timedelta(days=WEEK_DAYS)
    ]
    return (close / earlier[-1] - 1) * 100 if earlier else None


def trend(series: Series) -> Trend | None:
    if not series:
        return None
    return Trend(series[-1][0], series[-1][1], weekly_change_pct(series), below_high_pct(series))


def _new_points(series: Series, evaluated: str | None) -> list[int]:
    """Closes not checked yet. A new rule starts at the last close, never at old history."""
    if not series:
        return []
    if evaluated is None:
        return [len(series) - 1]
    done = date.fromisoformat(evaluated)
    start = series[-1][0] - timedelta(days=LOOKBACK_DAYS)
    return [index for index, (day, _) in enumerate(series) if day > done and day >= start]


def _checked(state: dict[str, Any], series: Series) -> None:
    if series and series[-1][0].isoformat() > (state.get("evaluated") or ""):
        state.update(evaluated=series[-1][0].isoformat(), last_day=series[-1][0].isoformat(), last_close=series[-1][1])


def evaluate_alert(alert: dict[str, Any], entry: dict[str, Any] | None, series: Series) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The next state of one price alert, and the event when it fires."""
    state = dict(entry) if entry else {"armed": True, "evaluated": None}
    level, above = alert["level"], alert["direction"] == "above"
    event = None
    for index in _new_points(series, state["evaluated"]):
        day, close = series[index]
        reached = close >= level if above else close <= level
        back = close <= level * (1 - REARM_FRACTION) if above else close >= level * (1 + REARM_FRACTION)
        if state["armed"] and reached:
            state.update(armed=False, fired_on=day.isoformat(), fired_close=close)
            event = {
                "kind": "alert", "symbol": alert["symbol"], "direction": alert["direction"],
                "level": level, "day": day, "close": close,
            }
        elif not state["armed"] and back:
            state["armed"] = True
    _checked(state, series)
    return state, event


def evaluate_dip(symbol: str, entry: dict[str, Any] | None, series: Series) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The dip rule: the global proxy closes at least 15% below its 52-week high."""
    state = dict(entry) if entry and entry.get("symbol") == symbol else {"symbol": symbol, "armed": True, "evaluated": None}
    event = None
    for index in _new_points(series, state["evaluated"]):
        below = below_high_pct(series[: index + 1])
        if below is None:
            continue
        day = series[index][0]
        if state["armed"] and below >= DIP_THRESHOLD_PCT:
            state.update(armed=False, fired_on=day.isoformat())
            event = {"kind": "dip", "symbol": symbol, "day": day, "below_pct": below}
        elif not state["armed"] and below <= DIP_REARM_PCT:
            state["armed"] = True
    _checked(state, series)
    if series:
        state["below_pct"] = below_high_pct(series)
    return state, event


def bond_changes(offers: list[BondOffer], stored: dict[str, float]) -> list[tuple[int, float, float]]:
    """(term in months, rate, previous rate) for each term whose rate changed."""
    changes = []
    for offer in offers:
        previous = offer.previous if offer.previous is not None else stored.get(str(offer.months))
        if previous is not None and abs(offer.rate - previous) > RATE_EPSILON:
            changes.append((offer.months, offer.rate, previous))
    return changes


def evaluate_bonds(entry: dict[str, Any] | None, offers: list[BondOffer], today: date) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Report a new savings bond offer once, and only when a rate changed."""
    entry = entry or {}
    offer_date = max(offer.offer_date for offer in offers)
    changes = bond_changes(offers, entry.get("rates") or {})
    event = None
    if entry.get("offer_date") != offer_date.isoformat() and changes and offer_date >= today - timedelta(days=NEW_OFFER_DAYS):
        event = {"kind": "bonds", "offer_date": offer_date, "changes": changes}
    return {"offer_date": offer_date.isoformat(), "rates": {str(offer.months): offer.rate for offer in offers}}, event


def fmt_price(value: float) -> str:
    return f"{value:,.4f}" if value < 1 else f"{value:,.2f}"


def fmt_pct(value: float) -> str:
    rounded = round(value, 1)
    return "0.0%" if rounded == 0 else f"{rounded:+.1f}%"


def fmt_rate(value: float) -> str:
    return f"{value:.2f}%"


def fmt_day(day: date) -> str:
    return day.strftime("%a %d %b")


def fmt_date(day: date) -> str:
    return day.strftime("%a %d %b %Y")


def fmt_term(months: int) -> str:
    return f"{months // 12} years" if months >= 24 and months % 12 == 0 else f"{months} months"


def fmt_below(pct: float) -> str:
    return "at its 52-week high" if pct < 0.05 else f"{pct:.1f}% below its 52-week high"


def daily_text(events: list[dict[str, Any]]) -> str | None:
    """One short plain-text markets note for the morning briefing, or None when no rule fired."""
    if not events:
        return None
    dips = [event for event in events if event["kind"] == "dip"]
    bonds = [event for event in events if event["kind"] == "bonds"]
    alerts = [event for event in events if event["kind"] == "alert"]
    parts = []
    if dips:
        parts.append(
            f"Dip rule level reached: review your plan. Global stocks ({dips[0]['symbol']}) closed "
            f"{dips[0]['below_pct']:.1f}% below their 52-week high on {fmt_day(dips[0]['day'])}."
        )
    if bonds:
        changes = bonds[0]["changes"]
        terms = ", ".join(f"{fmt_term(months)} {fmt_rate(rate)} (was {fmt_rate(old)})" for months, rate, old in changes[:3])
        parts.append(f"Savings bond rates changed: {terms}" + (f" and {len(changes) - 3} more." if len(changes) > 3 else "."))
    for alert in alerts[:2]:
        parts.append(
            f"Price alert: {alert['symbol']} closed at {fmt_price(alert['close'])} on {fmt_day(alert['day'])}. "
            f"Your alert: {alert['direction']} {fmt_price(alert['level'])}."
        )
    if len(alerts) > 2:
        parts.append(f"{len(alerts) - 2} more price alerts were reached. See /alerts.")
    text = " ".join(parts)
    if word_count(text) <= DAILY_WORD_LIMIT:
        return text
    short = []
    if dips:
        short.append("Dip rule level reached: review your plan.")
    if bonds:
        short.append("Savings bond rates changed.")
    if alerts:
        short.append("1 price alert was reached." if len(alerts) == 1 else f"{len(alerts)} price alerts were reached.")
    return " ".join([*short, "Details: /alerts and /markets."])


@dataclass(frozen=True)
class WeeklyView:
    global_symbol: str
    global_trend: Trend | None
    dip: dict[str, Any] | None
    us_trend: Trend | None
    deposit: DepositRate | None
    next_meeting: date | None
    fx: Trend | None
    bonds: list[BondOffer] | None
    watch: list[tuple[str, Trend | None]]
    alerts: list[tuple[dict[str, Any], dict[str, Any] | None]]
    missing: list[str]
    notes: list[str]


def _trend_line(label: str, item: Trend) -> str:
    line = f"{label}: {fmt_price(item.close)} on {fmt_day(item.day)}."
    if item.week_pct is not None:
        line += f" Week {fmt_pct(item.week_pct)}."
    if item.below_high_pct is not None:
        line += f" {fmt_below(item.below_high_pct)[0].upper()}{fmt_below(item.below_high_pct)[1:]}."
    return escape(line)


def alert_status(entry: dict[str, Any] | None) -> str:
    if not entry or not entry.get("evaluated"):
        return "not checked yet"
    if entry.get("armed", True):
        return "waiting"
    reached = date.fromisoformat(entry["fired_on"]) if entry.get("fired_on") else None
    if reached is None or not isinstance(entry.get("fired_close"), (int, float)):
        return "reached"
    return f"reached on {fmt_day(reached)} at {fmt_price(entry['fired_close'])}"


def render_weekly(view: WeeklyView) -> str:
    """The full weekly markets block as Telegram HTML. Every value is escaped."""
    lines = ["<b>Markets this week</b>", "<i>Information only, not advice. You decide and place every order.</i>"]
    stocks = []
    if view.global_trend:
        stocks.append(_trend_line(f"Global stocks ({view.global_symbol})", view.global_trend))
        if view.global_trend.below_high_pct is not None:
            reached = bool(view.dip) and view.dip.get("symbol") == view.global_symbol and view.dip.get("armed") is False
            stocks.append(
                f"Dip rule ({DIP_THRESHOLD_PCT:.0f}% below the 52-week high): "
                + ("reached. Review your plan." if reached else "not reached.")
            )
    if view.us_trend:
        stocks.append(_trend_line("S&P 500", view.us_trend))
    if stocks:
        lines.extend(["", "<b>Stocks</b>", *stocks])
    rates = []
    if view.deposit:
        line = f"ECB deposit rate: {fmt_rate(view.deposit.rate)} since {fmt_date(view.deposit.since)}"
        if view.deposit.previous is not None:
            line += f" (was {fmt_rate(view.deposit.previous)})"
        rates.append(escape(line + "."))
    if view.next_meeting:
        rates.append(escape(f"Next ECB rate decision: {fmt_date(view.next_meeting)}."))
    if view.fx:
        line = f"EUR/USD (ECB reference rate): {view.fx.close:.4f} on {fmt_day(view.fx.day)}."
        if view.fx.week_pct is not None:
            line += f" Week {fmt_pct(view.fx.week_pct)}."
        rates.append(escape(line))
    if view.bonds:
        terms = []
        for offer in view.bonds:
            term = f"{fmt_term(offer.months)} {fmt_rate(offer.rate)}"
            if offer.previous is not None and abs(offer.rate - offer.previous) > RATE_EPSILON:
                term += f" (was {fmt_rate(offer.previous)})"
            terms.append(term)
        offer_date = max(offer.offer_date for offer in view.bonds)
        rates.append(escape(f"Savings bonds, offer of {fmt_day(offer_date)}: " + ", ".join(terms) + "."))
    if rates:
        lines.extend(["", "<b>Rates</b>", *rates])
    if view.watch:
        lines.extend(["", "<b>Watchlist</b>"])
        lines.extend(
            _trend_line(symbol, item) if item else escape(f"{symbol}: no price data now.")
            for symbol, item in view.watch
        )
    if view.alerts:
        lines.extend(["", "<b>Price alerts</b>"])
        lines.extend(
            escape(f"{alert['symbol']} {alert['direction']} {fmt_price(alert['level'])}: {alert_status(entry)}.")
            for alert, entry in view.alerts
        )
    if not view.watch and not view.alerts:
        lines.extend(["", "Add symbols with /watch and price alerts with /alert."])
    if view.missing:
        lines.extend(["", "<i>" + escape("Not available now: " + ", ".join(view.missing) + ".") + "</i>"])
    lines.extend(f"<i>{escape(note)}</i>" for note in view.notes)
    lines.append("<i>Sources: EODHD end-of-day prices, ECB, Latvian Treasury.</i>")
    return "\n".join(lines)
