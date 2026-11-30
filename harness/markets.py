"""The opt-in markets capability: owner preferences, evaluation state and commands.

Watchlist symbols and alert levels are personal content. They live only in the
private container under ``system/mindme/`` and never reach logs, telemetry or Git.
Every external effect is injected: the data adapters and the blob container.
"""

from __future__ import annotations

import json
import logging
import math
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypeVar

from azure.core import MatchConditions
from azure.core.exceptions import AzureError, ResourceExistsError, ResourceModifiedError, ResourceNotFoundError

from execution_budget import BudgetExceeded, checkpoint, sdk_timeouts
from markets_data import SYMBOL, BondOffer, DepositRate, MarketDataError, Series
from markets_rules import (
    DIP_THRESHOLD_PCT, Trend, WeeklyView, alert_status, completed, daily_text, evaluate_alert,
    evaluate_bonds, evaluate_dip, fmt_day, fmt_price, render_weekly, trend,
)

log = logging.getLogger(__name__)

PREFS_BLOB = "system/mindme/markets-prefs.json"
STATE_BLOB = "system/mindme/markets-state.json"
CACHE_BLOB = "system/mindme/markets-cache.json"
DEFAULT_GLOBAL_PROXY = "VWCE.XETRA"
US_PROXY = "GSPC.INDX"
MAX_WATCHLIST = 8
MAX_ALERTS = 8
CACHE_HOURS = 12
CACHE_KEEP_DAYS = 3
MAX_DOCUMENT_BYTES = 64 * 1024
MAX_CACHE_BYTES = 512 * 1024
MAX_LEVEL = 1e9
_ID = re.compile(r"[0-9a-f]{12}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_LEVEL = re.compile(r"\d{1,9}(?:[.,]\d{1,6})?")
_COMMAND = re.compile(r"^/(watch|unwatch|alerts|alert)(?:@\w+)?(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
T = TypeVar("T")

SYMBOL_HELP = "Use the symbol with its exchange code, for example VWCE.XETRA or GSPC.INDX."
ALERT_HELP = (
    "Use /alert TICKER.EXCHANGE above PRICE or /alert TICKER.EXCHANGE below PRICE. "
    "Remove alerts with /alert clear TICKER.EXCHANGE."
)
LEVEL_HELP = "Use a price above zero, for example 52.5. Do not use a thousands separator."
SECTION_OFF = "Markets are not in your briefing now. Turn them on with /briefing +markets."


class MarketsError(RuntimeError):
    """A fixed snake_case code only."""


def empty_prefs() -> dict[str, Any]:
    return {"version": 1, "watchlist": [], "alerts": []}


def empty_state() -> dict[str, Any]:
    return {"version": 1, "alerts": {}, "dip": {}, "bonds": {}, "weekly": {}}


def _is_day(value: object) -> bool:
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_level(value: object) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) and 0 < value <= MAX_LEVEL
    )


def validate_prefs(document: object) -> None:
    """The owner's watchlist and alerts. Anything unexpected fails closed."""
    if (
        not isinstance(document, dict) or set(document) != {"version", "watchlist", "alerts"}
        or document["version"] != 1
    ):
        raise MarketsError("markets_prefs_invalid")
    watchlist, alerts = document["watchlist"], document["alerts"]
    if (
        not isinstance(watchlist, list) or len(watchlist) > MAX_WATCHLIST or len(set(map(str, watchlist))) != len(watchlist)
        or not all(isinstance(symbol, str) and SYMBOL.fullmatch(symbol) for symbol in watchlist)
        or not isinstance(alerts, list) or len(alerts) > MAX_ALERTS
    ):
        raise MarketsError("markets_prefs_invalid")
    identifiers, rules = set(), set()
    for alert in alerts:
        if (
            not isinstance(alert, dict) or set(alert) != {"id", "symbol", "direction", "level", "created_on"}
            or not isinstance(alert["id"], str) or not _ID.fullmatch(alert["id"])
            or not isinstance(alert["symbol"], str) or not SYMBOL.fullmatch(alert["symbol"])
            or alert["direction"] not in {"above", "below"} or not _is_level(alert["level"])
            or not _is_day(alert["created_on"])
            or alert["id"] in identifiers or (alert["symbol"], alert["direction"]) in rules
        ):
            raise MarketsError("markets_prefs_invalid")
        identifiers.add(alert["id"])
        rules.add((alert["symbol"], alert["direction"]))


def validate_state(document: object) -> None:
    """Evaluation memory written only by this module. Anything unexpected fails closed."""
    if (
        not isinstance(document, dict) or set(document) != {"version", "alerts", "dip", "bonds", "weekly"}
        or document["version"] != 1
        or not all(isinstance(document[key], dict) for key in ("alerts", "dip", "bonds", "weekly"))
        or len(document["alerts"]) > MAX_ALERTS
    ):
        raise MarketsError("markets_state_invalid")
    for identifier, entry in document["alerts"].items():
        if not _ID.fullmatch(identifier) or not isinstance(entry, dict) or type(entry.get("armed")) is not bool:
            raise MarketsError("markets_state_invalid")
        for key in ("evaluated", "fired_on", "last_day"):
            if entry.get(key) is not None and not _is_day(entry[key]):
                raise MarketsError("markets_state_invalid")
    for section in ("dip", "bonds", "weekly"):
        for key in ("evaluated", "fired_on", "last_day", "offer_date", "date"):
            value = document[section].get(key)
            if value is not None and not _is_day(value):
                raise MarketsError("markets_state_invalid")


class JsonDocument:
    """One small private JSON blob, written with ETag compare-and-swap."""

    def __init__(self, blob: Any, *, empty: Callable[[], dict[str, Any]], validate: Callable[[object], None], code: str) -> None:
        self._blob, self._empty, self._validate, self._code = blob, empty, validate, code

    def _load(self) -> tuple[dict[str, Any], str | None]:
        checkpoint()
        try:
            download = self._blob.download_blob(logging_enable=False, max_concurrency=1, **sdk_timeouts())
        except ResourceNotFoundError as error:
            if getattr(error, "error_code", None) in {None, "BlobNotFound"}:
                return self._empty(), None
            raise MarketsError(f"{self._code}_unavailable") from None
        except AzureError:
            raise MarketsError(f"{self._code}_unavailable") from None
        etag = getattr(download.properties, "etag", None)
        size = getattr(download.properties, "size", None)
        if not isinstance(etag, str) or not etag or type(size) is not int or not 0 <= size <= MAX_DOCUMENT_BYTES:
            raise MarketsError(f"{self._code}_invalid")
        try:
            document = json.loads(download.readall().decode("utf-8"))
        except AzureError:
            raise MarketsError(f"{self._code}_unavailable") from None
        except (ValueError, UnicodeError, RecursionError):
            raise MarketsError(f"{self._code}_invalid") from None
        self._validate(document)
        return document, etag

    def read(self) -> dict[str, Any]:
        return self._load()[0]

    def update(self, mutate: Callable[[dict[str, Any]], T]) -> T:
        for _ in range(4):
            document, etag = self._load()
            result = mutate(document)
            self._validate(document)
            payload = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
            if len(payload) > MAX_DOCUMENT_BYTES:
                raise MarketsError(f"{self._code}_capacity")
            try:
                if etag is None:
                    self._blob.upload_blob(payload, overwrite=False, logging_enable=False, **sdk_timeouts())
                else:
                    self._blob.upload_blob(
                        payload, overwrite=True, etag=etag, match_condition=MatchConditions.IfNotModified,
                        logging_enable=False, **sdk_timeouts(),
                    )
                checkpoint()
                return result
            except ResourceModifiedError:
                continue
            except ResourceExistsError:
                if etag is None:
                    continue
                raise MarketsError(f"{self._code}_unavailable") from None
            except AzureError:
                raise MarketsError(f"{self._code}_unavailable") from None
        raise MarketsError(f"{self._code}_conflict")


class PriceCache:
    """A best-effort private copy of recent closes, so repeated views spend no price requests."""

    def __init__(self, blob: Any) -> None:
        self._blob = blob

    def read(self) -> dict[str, tuple[datetime, Series]]:
        try:
            download = self._blob.download_blob(logging_enable=False, max_concurrency=1, **sdk_timeouts())
            if not isinstance(download.properties.size, int) or download.properties.size > MAX_CACHE_BYTES:
                return {}
            raw = json.loads(download.readall().decode("utf-8"))
            entries = {}
            for symbol, entry in raw["series"].items():
                fetched = datetime.fromisoformat(entry["fetched_at"])
                if not SYMBOL.fullmatch(symbol) or fetched.tzinfo is None:
                    continue
                closes = [(date.fromisoformat(day), float(close)) for day, close in entry["closes"]]
                if closes and all(math.isfinite(close) and close > 0 for _, close in closes):
                    entries[symbol] = (fetched, sorted(closes))
            return entries
        except ResourceNotFoundError:
            return {}
        except (AzureError, BudgetExceeded, AttributeError, KeyError, TypeError, ValueError, UnicodeError, RecursionError) as error:
            log.warning("markets cache unreadable error=%s", type(error).__name__)
            return {}

    def write(self, entries: dict[str, tuple[datetime, Series]]) -> None:
        payload = json.dumps({"version": 1, "series": {
            symbol: {"fetched_at": fetched.isoformat(), "closes": [[day.isoformat(), close] for day, close in closes]}
            for symbol, (fetched, closes) in entries.items()
        }}, separators=(",", ":")).encode("utf-8")
        if len(payload) > MAX_CACHE_BYTES:
            log.warning("markets cache over capacity size=%d", len(payload))
            return
        try:
            self._blob.upload_blob(payload, overwrite=True, logging_enable=False, **sdk_timeouts())
        except (AzureError, BudgetExceeded) as error:
            log.warning("markets cache not saved error=%s", type(error).__name__)


@dataclass
class MorningResult:
    text: str | None
    checked: int
    failed: int
    fired: int
    settle: Callable[[], None]
    # Set by the caller only when a sent message contained ``text``.
    delivered: bool = False


def parse_symbol(text: str) -> str | None:
    candidate = text.strip().upper()
    return candidate if SYMBOL.fullmatch(candidate) else None


def parse_level(text: str) -> float | None:
    if not _LEVEL.fullmatch(text):
        return None
    value = float(text.replace(",", "."))
    return value if 0 < value <= MAX_LEVEL else None


class Markets:
    """Evaluation, rendering and commands, with every data source and store injected."""

    def __init__(
        self, *, container: Any,
        eod: Callable[[str], Series],
        deposit: Callable[[], DepositRate],
        eurusd: Callable[[], Series],
        meetings: Callable[[], list[date]],
        bonds: Callable[[], list[BondOffer]],
        global_proxy: str = DEFAULT_GLOBAL_PROXY,
    ) -> None:
        self.prefs = JsonDocument(container.get_blob_client(PREFS_BLOB), empty=empty_prefs, validate=validate_prefs, code="markets_prefs")
        self.state = JsonDocument(container.get_blob_client(STATE_BLOB), empty=empty_state, validate=validate_state, code="markets_state")
        self.cache = PriceCache(container.get_blob_client(CACHE_BLOB))
        self.eod, self.deposit, self.eurusd, self.meetings, self.bonds = eod, deposit, eurusd, meetings, bonds
        self.global_proxy = global_proxy
        self._cached: dict[str, tuple[datetime, Series]] | None = None
        self._fetched: dict[str, tuple[datetime, Series]] = {}
        self.price_errors: set[str] = set()

    # --- prices -------------------------------------------------------------

    def _series(self, symbol: str, now: datetime, *, fresh: bool, allowance: list[int]) -> Series:
        """Closes for one symbol. Each request spends one call of the provider's daily allowance."""
        if symbol in self._fetched:
            return self._fetched[symbol][1]
        if not fresh:
            if self._cached is None:
                self._cached = self.cache.read()
            fetched, closes = self._cached.get(symbol, (None, []))
            if fetched is not None and timedelta(0) <= now - fetched < timedelta(hours=CACHE_HOURS):
                return closes
        if allowance[0] <= 0:
            raise MarketDataError("price_request_cap")
        allowance[0] -= 1
        try:
            closes = self.eod(symbol)
        except MarketDataError as error:
            self.price_errors.add(str(error))
            raise
        self._fetched[symbol] = (now, closes)
        return closes

    def _symbols(self, prefs: dict[str, Any]) -> set[str]:
        return {self.global_proxy, US_PROXY, *prefs["watchlist"], *(alert["symbol"] for alert in prefs["alerts"])}

    def _save_cache(self, now: datetime, keep: set[str]) -> None:
        if not self._fetched:
            return
        if self._cached is None:
            self._cached = self.cache.read()
        entries = {
            symbol: entry for symbol, entry in self._cached.items()
            if symbol in keep and timedelta(0) <= now - entry[0] < timedelta(days=CACHE_KEEP_DAYS)
        }
        entries.update(self._fetched)
        self.cache.write(entries)

    def _trend(self, symbol: str, now: datetime, allowance: list[int]) -> Trend | None:
        try:
            return trend(completed(self._series(symbol, now, fresh=False, allowance=allowance), now))
        except (MarketDataError, BudgetExceeded):
            return None

    # --- scheduled work -----------------------------------------------------

    def morning(self, now: datetime) -> MorningResult:
        """Check every rule against the newest closes. Nothing is saved until ``settle``."""
        today = now.astimezone(timezone.utc).date()
        prefs, state = self.prefs.read(), self.state.read()
        allowance = [1 + MAX_ALERTS]
        events: list[dict[str, Any]] = []
        updates: dict[str, Any] = {"alerts": {}}
        checked = failed = 0

        try:
            closes = completed(self._series(self.global_proxy, now, fresh=True, allowance=allowance), now)
            updates["dip"], event = evaluate_dip(self.global_proxy, state["dip"], closes)
            checked += 1
            events.extend([event] if event else [])
        except (MarketDataError, BudgetExceeded):
            failed += 1
        try:
            updates["bonds"], event = evaluate_bonds(state["bonds"], self.bonds(), today)
            checked += 1
            events.extend([event] if event else [])
        except (MarketDataError, BudgetExceeded):
            failed += 1
        for symbol in dict.fromkeys(alert["symbol"] for alert in prefs["alerts"]):
            try:
                closes = completed(self._series(symbol, now, fresh=True, allowance=allowance), now)
            except (MarketDataError, BudgetExceeded):
                failed += 1
                continue
            checked += 1
            for alert in prefs["alerts"]:
                if alert["symbol"] == symbol:
                    updates["alerts"][alert["id"]], event = evaluate_alert(alert, state["alerts"].get(alert["id"]), closes)
                    events.extend([event] if event else [])
        self._save_cache(now, self._symbols(prefs))

        def settle() -> None:
            current_ids = {alert["id"] for alert in self.prefs.read()["alerts"]}

            def apply(current: dict[str, Any]) -> None:
                for key in ("dip", "bonds"):
                    if key in updates:
                        current[key] = updates[key]
                merged = {**current["alerts"], **updates["alerts"]}
                current["alerts"] = {key: value for key, value in merged.items() if key in current_ids}

            self.state.update(apply)

        return MorningResult(daily_text(events), checked, failed, len(events), settle)

    def weekly(self, now: datetime) -> str:
        """The full block for the Sunday review and /markets. A failed source omits its line."""
        today = now.astimezone(timezone.utc).date()
        prefs, state = self.prefs.read(), self.state.read()
        allowance = [2 + MAX_WATCHLIST]
        missing: list[str] = []

        def attempt(label: str, load: Callable[[], T]) -> T | None:
            try:
                return load()
            except (MarketDataError, BudgetExceeded):
                missing.append(label)
                return None

        global_trend = self._trend(self.global_proxy, now, allowance)
        if global_trend is None:
            missing.append("global stocks")
        us_trend = self._trend(US_PROXY, now, allowance)
        if us_trend is None:
            missing.append("S&P 500")
        deposit = attempt("ECB deposit rate", self.deposit)
        meetings = attempt("next ECB decision", self.meetings)
        fx = attempt("EUR/USD", self.eurusd)
        bonds = attempt("savings bonds", self.bonds)
        watch = [(symbol, self._trend(symbol, now, allowance)) for symbol in prefs["watchlist"]]
        self._save_cache(now, self._symbols(prefs))
        notes = []
        if "price_source_not_configured" in self.price_errors:
            notes.append("Prices need the price source key. See docs/markets.md.")
        elif "price_source_limit" in self.price_errors:
            notes.append("The daily price request limit is used up. Prices return after midnight GMT.")
        return render_weekly(WeeklyView(
            global_symbol=self.global_proxy, global_trend=global_trend,
            us_trend=us_trend, deposit=deposit,
            next_meeting=next((day for day in meetings or [] if day >= today), None),
            fx=trend(fx) if fx else None, bonds=bonds, watch=watch,
            alerts=[(alert, state["alerts"].get(alert["id"])) for alert in prefs["alerts"]],
            missing=missing, notes=notes,
        ))

    def weekly_claimed(self, today: date) -> bool:
        return self.state.read()["weekly"].get("date") == today.isoformat()

    def claim_weekly(self, today: date) -> bool:
        """Claim today's weekly block before sending it, so a retry cannot repeat it silently."""
        def claim(current: dict[str, Any]) -> bool:
            if current["weekly"].get("date") == today.isoformat():
                return False
            current["weekly"] = {"date": today.isoformat(), "status": "sending"}
            return True
        return self.state.update(claim)

    def finish_weekly(self, today: date) -> None:
        def finish(current: dict[str, Any]) -> None:
            if current["weekly"].get("date") == today.isoformat():
                current["weekly"]["status"] = "sent"
        self.state.update(finish)

    # --- owner commands -----------------------------------------------------

    def command(self, text: str, now: datetime, *, section_on: bool | None) -> str:
        """Reply to /watch, /unwatch, /alert or /alerts. The reply is plain text."""
        match = _COMMAND.match(text.strip())
        if not match:
            return ALERT_HELP
        name, argument = match[1].lower(), (match[2] or "").strip()
        if name == "alerts":
            reply = self._overview()
        elif name == "watch":
            reply = self._watch(argument, now)
        elif name == "unwatch":
            reply = self._unwatch(argument)
        else:
            reply = self._alert(argument, now)
        if section_on is False and name != "unwatch":
            reply += "\n" + SECTION_OFF
        return reply

    def _check(self, symbol: str, now: datetime, prefs: dict[str, Any]) -> tuple[str, Trend | None]:
        """("ok", trend), ("missing", None) when the source has no such symbol, or ("unknown", None)."""
        try:
            closes = completed(self._series(symbol, now, fresh=False, allowance=[1]), now)
        except MarketDataError as error:
            return ("missing" if str(error) in {"symbol_not_found", "no_price_data"} else "unknown"), None
        except BudgetExceeded:
            return "unknown", None
        self._save_cache(now, self._symbols(prefs) | {symbol})
        return ("ok", trend(closes)) if closes else ("unknown", None)

    def _overview(self) -> str:
        prefs, state = self.prefs.read(), self.state.read()
        lines = [f"Price alerts ({len(prefs['alerts'])} of {MAX_ALERTS}):" if prefs["alerts"] else "No price alerts. Add one with /alert TICKER.EXCHANGE below PRICE."]
        for alert in prefs["alerts"]:
            entry = state["alerts"].get(alert["id"])
            line = f"\u2022 {alert['symbol']} {alert['direction']} {fmt_price(alert['level'])}: {alert_status(entry)}."
            if entry and entry.get("armed", True) and entry.get("last_day") and isinstance(entry.get("last_close"), (int, float)):
                line += f" Last close: {fmt_price(entry['last_close'])} on {fmt_day(date.fromisoformat(entry['last_day']))}."
            lines.append(line)
        dip = state["dip"] if state["dip"].get("symbol") == self.global_proxy else {}
        if not dip.get("evaluated"):
            status = "not checked yet"
        elif dip.get("armed", True):
            below = dip.get("below_pct")
            status = "not reached" + (f". Last check: {below:.1f}% below" if isinstance(below, (int, float)) else "")
        else:
            status = "reached on " + fmt_day(date.fromisoformat(dip["fired_on"])) if dip.get("fired_on") else "reached"
        lines.append(f"Dip rule ({self.global_proxy}, {DIP_THRESHOLD_PCT:.0f}% below the 52-week high): {status}.")
        lines.append(
            "Watchlist: " + ", ".join(prefs["watchlist"]) + "." if prefs["watchlist"]
            else "Watchlist: empty. Add a symbol with /watch TICKER.EXCHANGE."
        )
        lines.append("I check the rules each morning with the last closing prices. The full brief comes on Sunday.")
        return "\n".join(lines)

    def _watch(self, argument: str, now: datetime) -> str:
        prefs = self.prefs.read()
        if not argument:
            if not prefs["watchlist"]:
                return "Your watchlist is empty. Add a symbol with /watch TICKER.EXCHANGE, for example /watch VWCE.XETRA."
            return "Watchlist: " + ", ".join(prefs["watchlist"]) + ".\nRemove a symbol with /unwatch TICKER.EXCHANGE."
        symbol = parse_symbol(argument)
        if symbol is None:
            return SYMBOL_HELP
        if symbol in prefs["watchlist"]:
            return f"{symbol} is already on your watchlist."
        if len(prefs["watchlist"]) >= MAX_WATCHLIST:
            return f"Your watchlist is full ({MAX_WATCHLIST} symbols). Remove one with /unwatch first."
        status, item = self._check(symbol, now, prefs)
        if status == "missing":
            return f"The price source has no data for {symbol}. Check the symbol and its exchange code. Nothing was saved."

        def add(current: dict[str, Any]) -> bool:
            if symbol in current["watchlist"] or len(current["watchlist"]) >= MAX_WATCHLIST:
                return False
            current["watchlist"].append(symbol)
            return True

        if not self.prefs.update(add):
            return f"I did not add {symbol}. Your watchlist changed at the same time. Check it with /alerts."
        reply = f"Added {symbol} to your watchlist."
        if item:
            reply += f" Last close: {fmt_price(item.close)} on {fmt_day(item.day)}."
        else:
            reply += " I could not check this symbol with the price source now."
        return reply + " The weekly markets brief shows it on Sunday."

    def _unwatch(self, argument: str) -> str:
        symbol = parse_symbol(argument)
        if symbol is None:
            return SYMBOL_HELP
        if symbol not in self.prefs.read()["watchlist"]:
            return f"{symbol} is not on your watchlist."

        def remove(current: dict[str, Any]) -> None:
            if symbol in current["watchlist"]:
                current["watchlist"].remove(symbol)

        self.prefs.update(remove)
        return f"Removed {symbol} from your watchlist."

    def _alert(self, argument: str, now: datetime) -> str:
        parts = argument.split()
        if len(parts) == 2 and parts[0].lower() == "clear":
            return self._clear(parts[1])
        if len(parts) != 3 or parts[1].lower() not in {"above", "below"}:
            return ALERT_HELP
        symbol, direction, level = parse_symbol(parts[0]), parts[1].lower(), parse_level(parts[2])
        if symbol is None:
            return SYMBOL_HELP
        if level is None:
            return LEVEL_HELP
        prefs = self.prefs.read()
        replaces = any(alert["symbol"] == symbol and alert["direction"] == direction for alert in prefs["alerts"])
        if not replaces and len(prefs["alerts"]) >= MAX_ALERTS:
            return f"You have {MAX_ALERTS} price alerts, the maximum. Remove some with /alert clear TICKER.EXCHANGE first."
        status, item = self._check(symbol, now, prefs)
        if status == "missing":
            return f"The price source has no data for {symbol}. Check the symbol and its exchange code. Nothing was saved."
        alert = {
            "id": secrets.token_hex(6), "symbol": symbol, "direction": direction, "level": level,
            "created_on": now.astimezone(timezone.utc).date().isoformat(),
        }

        def save(current: dict[str, Any]) -> bool:
            current["alerts"] = [
                item for item in current["alerts"] if (item["symbol"], item["direction"]) != (symbol, direction)
            ]
            if len(current["alerts"]) >= MAX_ALERTS:
                return False
            current["alerts"].append(alert)
            return True

        if not self.prefs.update(save):
            return f"You have {MAX_ALERTS} price alerts, the maximum. Remove some with /alert clear TICKER.EXCHANGE first."
        lines = [f"{'Alert updated' if replaces else 'Alert saved'}: {symbol} {direction} {fmt_price(level)}."]
        if item:
            lines.append(f"Last close: {fmt_price(item.close)} on {fmt_day(item.day)}.")
            if (item.close >= level) if direction == "above" else (item.close <= level):
                lines.append(f"The last close is already {direction} this level. The next morning check reports it.")
        else:
            lines.append("I could not check this symbol with the price source now.")
        lines.append("I check alerts each morning with the last closing prices. An alert sends once. It sends again after the price moves back by 1%.")
        return "\n".join(lines)

    def _clear(self, argument: str) -> str:
        symbol = parse_symbol(argument)
        if symbol is None:
            return SYMBOL_HELP
        if not any(alert["symbol"] == symbol for alert in self.prefs.read()["alerts"]):
            return f"There are no price alerts for {symbol}."

        def clear(current: dict[str, Any]) -> int:
            before = len(current["alerts"])
            current["alerts"] = [alert for alert in current["alerts"] if alert["symbol"] != symbol]
            return before - len(current["alerts"])

        removed = self.prefs.update(clear)
        return f"Removed {removed} price alert{'s' if removed != 1 else ''} for {symbol}."
