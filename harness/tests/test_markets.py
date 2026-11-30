"""The opt-in markets capability: owner commands, private state and briefing integration.

Tickers and prices are synthetic. No test reaches a network or storage service.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError

import execution_budget as budget
import function_app as fa
from briefing_plan import markets_block, render_briefing
from markets import (
    ALERT_HELP, LEVEL_HELP, MAX_ALERTS, MAX_WATCHLIST, PREFS_BLOB, SECTION_OFF, STATE_BLOB, SYMBOL_HELP,
    Markets, MarketsError, MorningResult,
)
from markets_data import BondOffer, DepositRate, MarketDataError
from markets_rules import daily_text
from telegram_format import units, word_count
from test_briefing_webhook import request
from test_markets_rules import history
from test_telegram_voice import _ste_violations

NOW = datetime(2026, 11, 30, 7, 30, tzinfo=timezone.utc)
OFFER = [BondOffer(12, 3.25, 3.25, date(2026, 11, 25))]


class FakeBlob:
    """An in-memory blob with ETag compare-and-swap, like the private container."""

    def __init__(self) -> None:
        self.payload: bytes | None = None
        self.version = 0

    def download_blob(self, **_: object) -> SimpleNamespace:
        if self.payload is None:
            raise ResourceNotFoundError("missing")
        payload = self.payload
        return SimpleNamespace(
            properties=SimpleNamespace(etag=str(self.version), size=len(payload)), readall=lambda: payload,
        )

    def upload_blob(self, payload: bytes, *, overwrite: bool, etag: str | None = None, **_: object) -> None:
        if not overwrite and self.payload is not None:
            raise ResourceExistsError("exists")
        if etag is not None and etag != str(self.version):
            raise ResourceModifiedError("changed")
        self.payload, self.version = payload, self.version + 1

    def json(self) -> dict:
        return json.loads(self.payload) if self.payload else {}


class FakeContainer:
    def __init__(self) -> None:
        self.blobs: dict[str, FakeBlob] = {}

    def get_blob_client(self, name: str) -> FakeBlob:
        return self.blobs.setdefault(name, FakeBlob())


class Prices:
    """Synthetic end-of-day closes by symbol, counting each paid request."""

    def __init__(self, closes: dict[str, list[tuple[date, float]]], failures: dict[str, str] | None = None) -> None:
        self.closes, self.failures, self.requests = closes, failures or {}, []

    def __call__(self, symbol: str) -> list[tuple[date, float]]:
        self.requests.append(symbol)
        if symbol in self.failures:
            raise MarketDataError(self.failures[symbol])
        if symbol not in self.closes:
            raise MarketDataError("symbol_not_found")
        return self.closes[symbol]


def service(container: FakeContainer, prices: Prices, *, bonds: list[BondOffer] | None = None) -> Markets:
    return Markets(
        container=container, eod=prices,
        deposit=lambda: DepositRate(2.5, date(2026, 9, 16), 2.25),
        eurusd=lambda: [(date(2026, 11, 20), 1.099), (date(2026, 11, 27), 1.0957)],
        meetings=lambda: [date(2026, 10, 29), date(2026, 12, 17)],
        bonds=lambda: bonds or OFFER, global_proxy="TESTG.XETRA",
    )


def market() -> dict[str, list[tuple[date, float]]]:
    return {
        "TESTG.XETRA": history([100.0] * 256), "GSPC.INDX": history([5000.0] * 256),
        "TESTA.US": history([55.0] * 255 + [49.5]), "TESTB.XETRA": history([20.0] * 256),
    }


def test_owner_commands_validate_input_cap_lists_and_keep_symbols_in_private_prefs() -> None:
    container, prices = FakeContainer(), Prices(market())
    markets = service(container, prices)

    def run(text: str, section_on: bool | None = True) -> str:
        reply = markets.command(text, NOW, section_on=section_on)
        assert not _ste_violations(reply), reply
        return reply

    assert run("/watch") == (
        "Your watchlist is empty. Add a symbol with /watch TICKER.EXCHANGE, for example /watch VWCE.XETRA."
    )
    assert run("/watch testb.xetra") == (
        "Added TESTB.XETRA to your watchlist. Last close: 20.00 on Fri 27 Nov. "
        "The weekly markets brief shows it on Sunday."
    )
    assert run("/watch TESTB.XETRA") == "TESTB.XETRA is already on your watchlist."
    assert run("/watch TESTB") == SYMBOL_HELP
    assert "Nothing was saved" in run("/watch TESTZ.US")
    prices.failures["TESTC.US"] = "source_unavailable"
    assert "could not check this symbol" in run("/watch TESTC.US")
    for number in range(MAX_WATCHLIST - 2):
        prices.closes[f"TESTW{number}.US"] = history([10.0] * 5)
        run(f"/watch TESTW{number}.US")
    assert run("/watch TESTA.US") == "Your watchlist is full (8 symbols). Remove one with /unwatch first."
    assert run("/unwatch TESTC.US") == "Removed TESTC.US from your watchlist."
    assert run("/unwatch TESTC.US") == "TESTC.US is not on your watchlist."

    assert run("/alert TESTA.US sideways 5") == ALERT_HELP
    assert run("/alert TESTA.US below 0") == LEVEL_HELP
    assert run("/alert TESTA.US below 1,000.5") == LEVEL_HELP
    saved = run("/alert testa.us below 50")
    assert saved.startswith("Alert saved: TESTA.US below 50.00.\nLast close: 49.50 on Fri 27 Nov.")
    assert "already below this level" in saved
    assert run("/alert TESTA.US below 49,5").startswith("Alert updated: TESTA.US below 49.50.")
    assert run("/alert TESTA.US above 60", section_on=False).endswith(SECTION_OFF)
    prefs = container.blobs[PREFS_BLOB].json()
    assert [(item["symbol"], item["direction"], item["level"]) for item in prefs["alerts"]] == [
        ("TESTA.US", "below", 49.5), ("TESTA.US", "above", 60.0),
    ]
    assert "TESTA.US below 49.50: not checked yet." in run("/alerts")
    assert run("/alert clear TESTA.US") == "Removed 2 price alerts for TESTA.US."
    assert run("/alert clear TESTA.US") == "There are no price alerts for TESTA.US."
    for number in range(MAX_ALERTS):
        run(f"/alert TESTB.XETRA {'above' if number % 2 else 'below'} {number + 1}")
        prices.closes[f"TESTV{number}.US"] = history([10.0] * 5)
        run(f"/alert TESTV{number}.US below 1")
    assert run("/alert TESTA.US below 5").startswith(f"You have {MAX_ALERTS} price alerts, the maximum.")


def test_morning_check_saves_rule_state_only_when_settled_after_delivery() -> None:
    container, prices = FakeContainer(), Prices(market())
    service(container, prices).command("/alert TESTA.US below 50", NOW, section_on=True)
    state_before = container.blobs.get(STATE_BLOB, FakeBlob()).payload

    result = service(container, prices).morning(NOW)
    assert result.text == "Price alert: TESTA.US closed at 49.50 on Fri 27 Nov. Your alert: below 50.00."
    assert (result.checked, result.failed, result.fired) == (3, 0, 1)
    assert container.blobs.get(STATE_BLOB, FakeBlob()).payload == state_before
    # Delivery failed, so nothing was settled: the next morning reports the same crossing.
    assert service(container, prices).morning(NOW + timedelta(days=1)).text == result.text

    result.settle()
    assert service(container, prices).morning(NOW + timedelta(days=1)).text is None
    status = service(container, prices).command("/alerts", NOW, section_on=True)
    assert "TESTA.US below 50.00: reached on Fri 27 Nov at 49.50." in status


def test_morning_always_asks_for_new_closes_but_views_reuse_them_for_12_hours() -> None:
    container, prices = FakeContainer(), Prices(market())
    service(container, prices).command("/watch TESTB.XETRA", NOW, section_on=True)
    assert prices.requests == ["TESTB.XETRA"]

    first = service(container, prices).weekly(NOW + timedelta(hours=1))
    assert prices.requests[1:] == ["TESTG.XETRA", "GSPC.INDX"]  # the /watch check already saved TESTB
    assert service(container, prices).weekly(NOW + timedelta(hours=11)) == first
    assert len(prices.requests) == 3
    service(container, prices).morning(NOW + timedelta(hours=11))
    assert prices.requests[3:] == ["TESTG.XETRA"]
    service(container, prices).weekly(NOW + timedelta(hours=13))
    assert sorted(prices.requests[4:]) == ["GSPC.INDX", "TESTB.XETRA"]


def test_weekly_block_omits_failed_sources_and_explains_a_missing_key() -> None:
    container = FakeContainer()
    prices = Prices({}, {symbol: "price_source_not_configured" for symbol in ("TESTG.XETRA", "GSPC.INDX")})
    markets = service(container, prices)
    markets.eurusd = Mock(side_effect=MarketDataError("source_unavailable"))
    html = markets.weekly(NOW)
    assert "Not available now: global stocks, S&amp;P 500, EUR/USD." in html
    assert "Prices need the price source key." in html
    assert "ECB deposit rate: 2.50%" in html
    assert "Next ECB rate decision: Thu 17 Dec 2026." in html
    assert markets.claim_weekly(NOW.date()) is True
    assert markets.claim_weekly(NOW.date()) is False
    assert markets.weekly_claimed(NOW.date()) is True


def test_invalid_private_prefs_fail_closed_without_being_overwritten() -> None:
    container = FakeContainer()
    container.get_blob_client(PREFS_BLOB).payload = b'{"version": 1, "watchlist": ["not a symbol"], "alerts": []}'
    with pytest.raises(MarketsError, match="markets_prefs_invalid"):
        service(container, Prices(market())).command("/watch TESTB.XETRA", NOW, section_on=True)
    assert container.blobs[PREFS_BLOB].version == 0


# --- function_app wiring -----------------------------------------------------

@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch) -> Mock:
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "7")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "synthetic")
    monkeypatch.delenv("MINDME_MARKETS_ENABLED", raising=False)
    monkeypatch.delenv("MINDME_ACTION_BRIEFING_ENABLED", raising=False)
    monkeypatch.setattr(fa, "_verify_telegram_secret", lambda _: True)
    sent = Mock()
    monkeypatch.setattr(fa, "_telegram_send", sent)
    return sent


@pytest.mark.parametrize("text", ["/markets", "/alerts", "/watch TESTA.US", "/unwatch TESTA.US", "/alert TESTA.US below 5"])
def test_markets_are_off_by_default_with_no_storage_or_network(owner: Mock, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    unexpected = Mock(side_effect=AssertionError("markets must not run while disabled"))
    monkeypatch.setattr(fa, "_markets_service", unexpected)
    monkeypatch.setattr(fa, "_briefing_prefs", unexpected)
    response = fa.telegram_webhook(request({"message": {"chat": {"id": 7}, "text": text}}))
    assert response.status_code == 200
    owner.assert_called_once_with(7, "Markets are disabled. Nothing was checked or changed.")
    assert fa._markets_morning() is None
    fa._deliver_weekly_markets(7, 100)


def test_the_markets_section_exists_only_while_markets_are_enabled(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fa, "_read_os_text", lambda _path: "")
    assert "markets" not in fa.BRIEFING_SECTION_NAMES
    assert fa._briefing_prefs() == list(fa.BRIEFING_SECTION_NAMES)
    monkeypatch.setattr(fa, "_read_os_text", lambda _path: '{"sections": ["focus", "markets"]}')
    assert fa._briefing_prefs() == ["focus"]
    monkeypatch.setattr(fa, "_save_briefing_prefs", Mock(side_effect=AssertionError("must not save")))
    for argument in ("+markets", "-markets", "markets weather"):
        assert fa._handle_briefing_command(argument) == "Markets are disabled. Your briefing preferences are unchanged."
    assert "markets" not in fa._handle_briefing_command("")

    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    assert fa._briefing_prefs() == ["focus", "markets"]
    assert "✅ markets — market brief on Sunday" in fa._handle_briefing_command("")
    saved = []
    monkeypatch.setattr(fa, "_save_briefing_prefs", lambda sections: saved.append(sections) or True)
    fa._handle_briefing_command("-markets")
    assert saved == [["focus"]]


def test_commands_reach_only_the_allowed_chat_and_reply_after_saving(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    container, prices = FakeContainer(), Prices(market())
    monkeypatch.setattr(fa, "_markets_service", lambda: service(container, prices))
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["markets"])
    forwarded = Mock()
    monkeypatch.setattr(fa, "_forward_to_memex", forwarded)
    stranger = fa.telegram_webhook(request({"message": {"chat": {"id": 8}, "text": "/watch TESTB.XETRA"}}))
    assert stranger.status_code == 200 and not owner.called and not container.blobs
    response = fa.telegram_webhook(request({"message": {"chat": {"id": 7}, "text": "/watch@synthetic_bot TESTB.XETRA"}}))
    assert response.status_code == 200
    assert owner.call_args.args[1].startswith("Added TESTB.XETRA to your watchlist.")
    forwarded.assert_not_called()
    html = Mock(return_value=1)
    monkeypatch.setattr(fa, "_telegram_proposal_send", html)
    fa.telegram_webhook(request({"message": {"chat": {"id": 7}, "text": "/markets"}}))
    assert html.call_args.args[1].startswith("<b>Markets this week</b>")
    assert html.call_args.kwargs == {"parse_mode": "HTML"}


NOTE = "Dip rule level reached: review your plan."


def morning_markets(monkeypatch: pytest.MonkeyPatch, events: list, sections: list[str] | None = None) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.delenv("MINDME_DAILY_EVOLVE_ENABLED", raising=False)
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: sections or ["markets"])
    settle = Mock(side_effect=lambda: events.append(("settle", None)))
    checker = Mock()
    checker.morning.side_effect = lambda now: MorningResult(NOTE, 2, 0, 1, settle)
    monkeypatch.setattr(fa, "_markets_service", lambda: checker)


def test_companion_morning_adds_the_markets_line_and_settles_only_after_delivery(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    events: list = []
    morning_markets(monkeypatch, events)
    monkeypatch.setattr(fa, "_mirror_freshness", Mock(side_effect=AssertionError("markets alone read no personal context")))
    seeds: list[str] = []
    monkeypatch.setattr(fa, "_ask_companion", lambda seed: seeds.append(seed) or "Synthetic briefing.")
    owner.side_effect = lambda chat, text: events.append(("send", text))
    fa.morning_briefing_timer(None)
    assert events == [("send", f"Synthetic briefing.\n\nMarkets: {NOTE}"), ("settle", None)]
    assert "do not call any tools" in seeds[0]  # markets are not an input of the briefing itself
    events.clear()
    owner.side_effect = fa.TelegramDeliveryError("synthetic")
    with pytest.raises(fa.TelegramDeliveryError):
        fa.morning_briefing_timer(None)
    assert events == []


@pytest.mark.parametrize("outcome", ["sent", "earlier_message", "failed"])
def test_action_briefing_settles_only_when_a_sent_message_held_the_note(owner: Mock, monkeypatch: pytest.MonkeyPatch, outcome: str) -> None:
    events: list = []
    morning_markets(monkeypatch, events)
    monkeypatch.setenv("MINDME_ACTION_BRIEFING_ENABLED", "true")
    monkeypatch.setattr(fa, "_task_maintenance", lambda: None)
    monkeypatch.setattr(fa, "_knowledge_loop", Mock)
    loop = Mock()
    if outcome == "failed":
        loop.deliver.side_effect = fa.PlanError("synthetic_failure")
    else:
        # deliver() may complete a message prepared earlier today, which has no markets note.
        loop.deliver.return_value = "<b>Morning focus</b>" + ("\n\n" + markets_block(NOTE) if outcome == "sent" else "")
    factory = Mock(return_value=loop)
    monkeypatch.setattr(fa, "_briefing_loop", factory)
    owner.side_effect = lambda chat, text: events.append(("send", text))
    if outcome == "failed":
        with pytest.raises(RuntimeError):
            fa.morning_briefing_timer(None)
        assert events[0][1].endswith(f"Try /briefing now.\n\nMarkets: {NOTE}")
    else:
        fa.morning_briefing_timer(None)
    factory.assert_called_once_with(markets_line=NOTE)
    assert loop.deliver.call_args.args[1] == []
    assert (events[-1:] == [("settle", None)]) is (outcome != "earlier_message")


def test_the_markets_check_and_save_take_no_time_from_the_briefing_or_the_review(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]
    monkeypatch.setattr(budget.time, "monotonic", lambda: clock[0])
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setenv("MINDME_DAILY_EVOLVE_ENABLED", "true")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["focus", "knowledge", "markets"])
    events: list = []

    def check(now: datetime) -> MorningResult:
        clock[0] += 9  # a slow price source, inside the check's own 10 s
        return MorningResult(NOTE, 1, 0, 1, lambda: events.append(("settle", budget.remaining_seconds())))

    def briefing(markets: MorningResult) -> None:
        events.append(("briefing", budget.remaining_seconds()))
        clock[0] += 74
        budget.checkpoint()
        markets.delivered = True

    def settle_slowly() -> None:
        clock[0] += 9

    monkeypatch.setattr(fa, "_markets_service", lambda: SimpleNamespace(morning=check))
    monkeypatch.setattr(fa, "_deliver_morning_briefing", briefing)
    monkeypatch.setattr(fa, "_evolve_loop", lambda: SimpleNamespace(run=lambda today: events.append(("review", budget.remaining_seconds()))))
    original_settle = fa._markets_settle
    monkeypatch.setattr(fa, "_markets_settle", lambda result: (original_settle(result), settle_slowly()))
    fa.morning_briefing_timer(None)
    assert events == [("briefing", 75), ("settle", 10), ("review", 170)]


def test_briefing_now_does_not_pass_markets_to_the_briefing(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setenv("MINDME_ACTION_BRIEFING_ENABLED", "true")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["markets"])
    monkeypatch.setattr(fa, "_knowledge_reply", lambda *_: False)
    monkeypatch.setattr(fa, "_evolve_reply", lambda *_: None)
    monkeypatch.setattr(fa, "_proposal_reply", lambda *_: None)
    loop = Mock()
    loop.details.return_value = "Synthetic details."
    monkeypatch.setattr(fa, "_briefing_loop", lambda: loop)
    for command in ("/briefing now", "/briefing details"):
        assert fa.telegram_webhook(request({"message": {"chat": {"id": 7}, "text": command}})).status_code == 200
    assert loop.deliver.call_args.args[1] == [] and loop.details.call_args.args[1] == []


def test_a_markets_failure_never_blocks_the_morning_briefing(owner: Mock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["focus", "markets"])
    monkeypatch.setattr(fa, "_markets_service", Mock(side_effect=KeyError("AZURE_STORAGE_ACCOUNT")))
    monkeypatch.setattr(fa, "_mirror_freshness", lambda today: {"status": "current"})
    monkeypatch.setattr(fa, "_ask_companion", lambda seed: "Synthetic briefing.")
    fa.morning_briefing_timer(None)
    owner.assert_called_once_with(7, "Synthetic briefing.")
    assert "markets check unavailable error=KeyError" in caplog.text


@pytest.mark.parametrize("value", ["&<> " * 200, "\U0001f642 " * 350, "a " * 350])
def test_the_markets_line_always_fits_the_one_minute_morning_overview(value: str) -> None:
    """The overview is capped at 190 words: the markets note follows its required blocks."""
    task = {
        "path": "tasks/synthetic.md", "title": value, "next_action": value, "waiting_for": value,
        "deadline": "2026-11-30", "url": "https://github.com/example/vault/blob/main/tasks/synthetic.md",
    }
    note = daily_text([
        {"kind": "dip", "symbol": "TESTG.XETRA", "day": date(2026, 11, 27), "below_pct": 15.24},
        {"kind": "alert", "symbol": "TESTABCDEFGHIJ.XETRA", "direction": "below", "level": 123456.78,
         "day": date(2026, 11, 27), "close": 123000.12},
    ])
    assert word_count(note) <= 35
    context = {
        "tasks": [task], "warnings": ["Some source excerpts are shortened."],
        "results": [{"id": "r", "url": task["url"]}],
        "extras": {"freshness": {"status": "stale", "age_days": 53}, "weather": "Light rain, 14 C.", "markets": note},
    }
    plan = {"focus": value, "focus_task": task, "focus_path": task["path"], "changes": [], "proposal": {"id": "p"}}
    text, _ = render_briefing(plan, context, date(2026, 11, 30))
    assert markets_block(note) in text
    assert word_count(text) <= 190 and units(text) <= 3200


def test_weekly_timer_sends_the_markets_block_once_after_the_review(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["markets"])
    monkeypatch.setattr(fa, "_vault_state", lambda: {
        "inbox": {"count": 0}, "projects": {"open_count": 0}, "stale_areas": [],
    })
    monkeypatch.setattr(fa, "_compose_review_nudge", lambda state: "Synthetic weekly nudge.")
    container, prices = FakeContainer(), Prices(market())
    monkeypatch.setattr(fa, "_markets_service", lambda: service(container, prices))
    events: list = []
    owner.side_effect = lambda chat, text: events.append(text)
    monkeypatch.setattr(fa, "_telegram_proposal_send", lambda chat, text, keyboard, **kwargs: events.append(text) or 1)
    fa.weekly_review_timer(None)
    fa.weekly_review_timer(None)
    assert events[0] == "Synthetic weekly nudge." and events[2] == "Synthetic weekly nudge."
    assert events[1].startswith("<b>Markets this week</b>") and len(events) == 3
    assert container.blobs[STATE_BLOB].json()["weekly"]["status"] == "sent"


def test_a_weekly_markets_failure_fails_the_run_without_hiding_the_review(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["markets"])
    monkeypatch.setattr(fa, "_vault_state", lambda: {"inbox": {"count": 0}, "projects": {"open_count": 0}, "stale_areas": []})
    monkeypatch.setattr(fa, "_compose_review_nudge", lambda state: "Synthetic weekly nudge.")
    monkeypatch.setattr(fa, "_markets_service", Mock(side_effect=MarketsError("markets_state_unavailable")))
    with pytest.raises(RuntimeError, match="Weekly markets brief incomplete"):
        fa.weekly_review_timer(None)
    owner.assert_called_once_with(7, "Synthetic weekly nudge.")


def test_the_weekly_block_starts_only_with_time_left_before_the_host_timeout(owner: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    unexpected = Mock(side_effect=AssertionError("no time is left for markets"))
    monkeypatch.setattr(fa, "_markets_service", unexpected)
    monkeypatch.setattr(fa, "_briefing_prefs", unexpected)
    with pytest.raises(RuntimeError, match="Weekly markets brief incomplete"):
        fa._deliver_weekly_markets(7, 12)
    owner.assert_not_called()


def test_market_requests_and_logs_carry_no_key_symbol_or_level(owner: Mock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("MINDME_MARKETS_ENABLED", "true")
    monkeypatch.setenv("MINDME_MARKETS_EOD_API_KEY", "synthetic-price-key-7f3a")
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["markets"])
    container = FakeContainer()
    monkeypatch.setattr(fa, "_os_container_client", lambda: container)
    attributes: dict[str, object] = {}

    class Span:
        def __enter__(self) -> "Span":
            return self

        def __exit__(self, *_: object) -> bool:
            return False

        def set_attribute(self, key: str, value: object) -> None:
            attributes[key] = value

    tracer = Mock()
    tracer.start_as_current_span.return_value = Span()
    monkeypatch.setattr(fa, "tracer", tracer)
    client = Mock()
    rows = [{"date": day.isoformat(), "close": close} for day, close in history([55.0] * 255 + [49.5])]
    client.get.return_value = httpx.Response(200, content=json.dumps(rows).encode())
    monkeypatch.setattr(fa, "_http_client", lambda: client)

    fa.telegram_webhook(request({"message": {"chat": {"id": 7}, "text": "/alert TESTSECRET.US below 50.25"}}))
    assert owner.call_args.args[1].startswith("Alert saved: TESTSECRET.US below 50.25.")
    assert fa._markets_morning() is not None

    assert tracer.start_as_current_span.call_args.args == ("markets.fetch",)
    assert set(attributes) == {"markets.source", "http.status_code", "response.length"}
    assert client.get.call_args.kwargs["follow_redirects"] is False
    for secret in ("TESTSECRET", "50.25", "synthetic-price-key-7f3a"):
        assert secret not in caplog.text
        assert all(secret not in str(value) for value in attributes.values())
