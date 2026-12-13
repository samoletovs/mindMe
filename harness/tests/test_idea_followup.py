"""Tell me more and Create GitHub issue for a daily idea, without live services."""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call

import httpx
import pytest
from openai import APITimeoutError

import function_app as fa
from briefing_state import _encode
from evolve_loop import DailyEvolve
from execution_budget import BudgetExceeded, execution_budget, remaining_seconds
from idea_followup import (
    MADE_ISSUE, MAX_BRIEFS_PER_DAY, RELEASE_RESERVE_SECONDS, WANTED_DETAILS, FollowUpError, IdeaFollowUp,
    brief_keyboard, brief_schema, clean_url, issue_body, issue_button, validate_brief,
)
from test_briefing_loop import MemoryStore
from test_briefing_webhook import request
from test_vault_evolve import TEXT, TODAY, context, generated

KEY = TODAY.isoformat()
QUESTION = "How do teams design a pilot that changes one variable?"
RESEARCH = {"text": "Public research text about pilot design.", "citations": [
    {"url": "https://example.org/pilots?utm_source=openai", "title": "Pilot design guide"},
    {"url": "https://example.org/pilots", "title": "The same page again"},
]}
BRIEF = {
    "what": "A pilot that changes one variable shows which change caused the result.",
    "practices": [
        {"text": "Teams change one thing in each pilot.", "source": 1},
        {"text": "Write the expected result before the pilot.", "source": 0},
    ],
    "plan": ["Choose the one variable.", "Run the pilot for one week."],
    "watch_out": "A short pilot can miss slow effects.",
    "effort": "1 to 2 hours",
}


@pytest.fixture
def idea():
    store = MemoryStore()
    data = context()
    clock = lambda: datetime(2026, 9, 14, 8, 0, tzinfo=timezone.utc)  # noqa: E731
    loop = DailyEvolve(
        store=store, sources=lambda metadata: copy.deepcopy(data), generate=lambda packet: generated(),
        publish=lambda *args: {"status": "submitted", "pr_url": "https://github.com/example/mindVault/pull/2"},
        send=Mock(return_value=101), revision=lambda path: data["sources"][0]["revision"], clock=clock,
        web_search=True,
    )
    loop.run(TODAY)
    sends: list = []
    created: list = []

    def send_html(text, keyboard):
        sends.append((text, keyboard))
        return 200 + len(sends)

    def create_issue(title, body):
        created.append((title, body))
        return {"url": "https://github.com/example/mindVault/issues/7", "number": 7}

    follow = IdeaFollowUp(
        store=store, revision=lambda path: data["sources"][0]["revision"],
        research=Mock(return_value=copy.deepcopy(RESEARCH)), brief=Mock(return_value=copy.deepcopy(BRIEF)),
        send_html=send_html, create_issue=create_issue, find_issue=Mock(return_value=None), clock=clock,
    )
    return SimpleNamespace(follow=follow, loop=loop, store=store, data=data, sends=sends, created=created)


def test_tell_me_more_researches_only_the_public_question_and_offers_an_issue(idea):
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "sent", "message_id": 201}
    idea.follow.research.assert_called_once_with(QUESTION)
    packet = idea.follow.brief.call_args.args[0]
    assert packet["research"]["sources"] == [{"number": 1, "title": "Pilot design guide", "domain": "example.org"}]
    assert packet["notes"] == [{"title": "Pilot evidence", "quote": TEXT}]
    assert packet["idea"]["title"] == "Change one variable in the next pilot"
    text, keyboard = idea.sends[0]
    assert keyboard == brief_keyboard(KEY, "F1")
    assert '<a href="https://example.org/pilots">example.org</a>' in text
    assert "utm_source" not in text
    # The owner sees the exact text that went to the web.
    assert f"I searched the web for \u201c{QUESTION}\u201d." in text
    assert "1. Choose the one variable.\n2. Run the pilot for one week." in text
    record = idea.store.read()["deliveries"][KEY]
    assert record["feedback"]["F1"]["text"] == WANTED_DETAILS
    assert idea.loop.target(201) == (KEY, "F1")
    _encode(idea.store.read())


def test_a_repeated_tap_or_webhook_retry_never_pays_or_sends_twice(idea):
    idea.follow.more(KEY, "F1", TODAY)
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "already", "message_id": 201}
    assert idea.follow.research.call_count == idea.follow.brief.call_count == len(idea.sends) == 1


def test_a_live_claim_blocks_a_concurrent_request(idea):
    record = idea.store.state["deliveries"][KEY]
    record["follow_ups"] = {"F1": {"brief": {
        "status": "preparing", "lease_until": datetime(2026, 9, 14, 8, 1, tzinfo=timezone.utc).timestamp(),
        "requested_on": KEY,
    }}}
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "busy"}
    idea.follow.research.assert_not_called()


def test_without_web_search_the_brief_says_so_and_has_no_web_links(idea):
    idea.follow.research = None
    idea.follow.brief.return_value = {**BRIEF, "practices": [{"text": "Teams change one thing.", "source": 0}]}
    idea.follow.more(KEY, "F1", TODAY)
    assert idea.follow.brief.call_args.args[0]["research"] is None
    text = idea.sends[0][0]
    assert "I did not search the web" in text and "example.org" not in text


def test_the_daily_limit_bounds_paid_requests(idea):
    other = idea.store.state["deliveries"][KEY]
    other["follow_ups"] = {
        f"F{index}": {"brief": {"status": "sent", "requested_on": KEY, "message_id": 300 + index}}
        for index in range(2, 2 + MAX_BRIEFS_PER_DAY)
    }
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "limit"}
    idea.follow.research.assert_not_called()


def test_failed_attempts_count_toward_the_daily_limit(idea):
    # A retried update must not buy a new web search and model call each time.
    idea.follow.brief.side_effect = FollowUpError("invalid_model_brief")
    for _ in range(MAX_BRIEFS_PER_DAY):
        with pytest.raises(FollowUpError):
            idea.follow.more(KEY, "F1", TODAY)
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "limit"}
    assert idea.follow.research.call_count == idea.follow.brief.call_count == MAX_BRIEFS_PER_DAY


def test_an_uncertain_delivery_is_sent_again_from_the_saved_brief_without_paying_twice(idea):
    first = idea.follow.send_html
    idea.follow.send_html = Mock(side_effect=fa.TelegramDeliveryError("Telegram send unconfirmed (ReadTimeout)"))
    with pytest.raises(fa.TelegramDeliveryError):
        idea.follow.more(KEY, "F1", TODAY)
    saved = idea.store.read()["deliveries"][KEY]["follow_ups"]["F1"]["brief"]
    assert saved["status"] == "uncertain" and saved["text"]
    idea.follow.send_html = first
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "sent", "message_id": 201, "resent": True}
    assert idea.sends[0][0] == saved["text"]
    assert idea.follow.research.call_count == idea.follow.brief.call_count == 1
    assert idea.loop.target(201) == (KEY, "F1")
    assert "text" not in idea.store.read()["deliveries"][KEY]["follow_ups"]["F1"]["brief"]
    assert idea.follow.issue(KEY, "F1", 201, TODAY)["status"] == "created"


def test_a_question_that_copies_private_text_is_not_searched(idea):
    # Saved by an earlier version: the check runs again before each search.
    copied = "How often has the operating procedure changed at other labs?"
    record = idea.store.state["deliveries"][KEY]
    record["cards"]["F1"]["research_question"] = copied
    record["parts"][0]["text"] = record["parts"][0]["text"].replace(QUESTION, copied)
    idea.follow.brief.return_value = {**BRIEF, "practices": [{"text": "Teams change one thing.", "source": 0}]}
    idea.follow.more(KEY, "F1", TODAY)
    idea.follow.research.assert_not_called()
    assert "I did not search the web" in idea.sends[0][0]


def test_a_question_the_card_did_not_show_is_never_searched(idea):
    # For example, the card was made while web search was off, or by an older build.
    record = idea.store.state["deliveries"][KEY]
    record["parts"][0]["text"] = record["parts"][0]["text"].split("\n<i>Tell me more searches", 1)[0]
    idea.follow.brief.return_value = {**BRIEF, "practices": [{"text": "Teams change one thing.", "source": 0}]}
    idea.follow.more(KEY, "F1", TODAY)
    idea.follow.research.assert_not_called()
    assert "I did not search the web" in idea.sends[0][0]


def test_paid_work_stops_early_so_a_failure_can_release_its_claim(idea):
    left: list = []

    def brief(packet):
        left.append(remaining_seconds())
        raise BudgetExceeded()

    idea.follow.brief = brief
    with execution_budget(60):
        with pytest.raises(BudgetExceeded):
            idea.follow.more(KEY, "F1", TODAY)
        assert remaining_seconds() > RELEASE_RESERVE_SECONDS
    assert left[0] <= 60 - RELEASE_RESERVE_SECONDS
    assert idea.store.read()["deliveries"][KEY]["follow_ups"]["F1"]["brief"]["status"] == "failed"


def test_changed_notes_make_the_idea_unavailable_and_remove_derived_text(idea):
    idea.follow.more(KEY, "F1", TODAY)
    idea.data["sources"][0]["revision"] = None
    assert idea.follow.issue(KEY, "F1", 201, TODAY) == {"status": "unavailable"}
    assert idea.follow.more(KEY, "F1", TODAY) == {"status": "unavailable"}
    encoded = _encode(idea.store.read())
    assert BRIEF["what"].encode() not in encoded
    assert idea.loop.target(201) == (KEY, "F1")
    assert not idea.created and idea.follow.research.call_count == 1


def test_a_failed_brief_releases_the_claim_so_the_owner_can_try_again(idea):
    idea.follow.brief.side_effect = [FollowUpError("invalid_model_brief"), copy.deepcopy(BRIEF)]
    with pytest.raises(FollowUpError, match="invalid_model_brief"):
        idea.follow.more(KEY, "F1", TODAY)
    assert idea.store.read()["deliveries"][KEY]["follow_ups"]["F1"]["brief"]["status"] == "failed"
    assert idea.follow.more(KEY, "F1", TODAY)["status"] == "sent"


def test_the_issue_is_created_once_from_the_details_message_with_a_hidden_marker(idea):
    idea.follow.more(KEY, "F1", TODAY)
    result = idea.follow.issue(KEY, "F1", 201, TODAY)
    assert result == {"status": "created", "url": "https://github.com/example/mindVault/issues/7", "number": 7}
    title, body = idea.created[0]
    assert title == "Idea: Change one variable in the next pilot"
    assert body.startswith(f"<!-- mindme-idea:{KEY}:F1:")
    assert "## Plan\n\n1. Choose the one variable.\n2. Run the pilot for one week." in body
    assert "- Web: [Pilot design guide](<https://example.org/pilots>)" in body
    assert "- Note: [Pilot evidence](<https://github.com/example/mindVault/blob/" in body
    assert idea.follow.issue(KEY, "F1", 201, TODAY)["status"] == "exists"
    assert len(idea.created) == 1
    assert idea.store.read()["deliveries"][KEY]["feedback"]["F1"]["text"] == MADE_ISSUE


def test_the_issue_needs_the_details_message_not_the_card(idea):
    assert idea.follow.issue(KEY, "F1", 101, TODAY) == {"status": "unavailable"}
    idea.follow.more(KEY, "F1", TODAY)
    assert idea.follow.issue(KEY, "F1", 101, TODAY) == {"status": "unavailable"}
    assert not idea.created


def test_an_uncertain_issue_is_found_by_its_marker_and_never_created_twice(idea):
    idea.follow.more(KEY, "F1", TODAY)
    idea.follow.create_issue = Mock(side_effect=FollowUpError("issue_unconfirmed"))
    with pytest.raises(FollowUpError, match="issue_unconfirmed"):
        idea.follow.issue(KEY, "F1", 201, TODAY)
    issue = idea.store.read()["deliveries"][KEY]["follow_ups"]["F1"]["issue"]
    assert issue["status"] == "uncertain"
    found = {"url": "https://github.com/example/mindVault/issues/9", "number": 9}
    idea.follow.find_issue = Mock(return_value=found)
    idea.follow.create_issue = Mock()
    assert idea.follow.issue(KEY, "F1", 201, TODAY) == {"status": "exists", **found}
    idea.follow.find_issue.assert_called_once_with(issue["marker"])
    idea.follow.create_issue.assert_not_called()


def test_issue_text_cannot_open_links_images_or_html():
    body = issue_body(
        {"idea": "Use ![x](https://evil.example/a.png) and <script>alert(1)</script> [here](javascript:x)",
         "why": "Because *this* matters", "step": "Run `rm -rf` | not"},
        BRIEF, [], [], date_key=KEY, marker="mindme-idea:x", web=False,
    )
    # Every bracket and angle bracket from model text is escaped, so GitHub renders text, not markup.
    idea_text = body.split("\n## What it is", 1)[0].split("\n", 1)[1]
    assert not re.search(r"(?<!\\)\]\(|(?<!\\)<|!\[", idea_text.replace("\\![", ""))
    assert "\\<script\\>" in body and "\\*this\\*" in body and "The web was not searched" in body


@pytest.mark.parametrize(("url", "expected"), [
    ("https://example.org/a?utm_source=openai&id=4", "https://example.org/a?id=4"),
    ("https://example.org/a#part", "https://example.org/a"),
    ("http://example.org/a", None),
    ("https://user:secret@example.org/a", None),
    ("https://example.org/a?token=abc", None),
    ("javascript:alert(1)", None),
    ('https://example.org/"><b>x</b>', None),
])
def test_web_links_are_public_https_without_tracking_or_secrets(url, expected):
    assert clean_url(url) == expected


def test_a_brief_cannot_cite_a_source_the_research_did_not_return():
    assert "enum" in brief_schema(1)["properties"]["practices"]["items"]["properties"]["source"]
    with pytest.raises(FollowUpError):
        validate_brief({**BRIEF, "practices": [{"text": "A practice.", "source": 2}]}, 1)
    with pytest.raises(FollowUpError):
        validate_brief({**BRIEF, "effort": "forever"}, 1)


# --- Webhook routing --------------------------------------------------------


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "7")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "synthetic")
    monkeypatch.setenv("MINDME_DAILY_EVOLVE_ENABLED", "true")
    monkeypatch.setenv("MINDME_ACTION_BRIEFING_ENABLED", "false")
    loop, follow, telegram = Mock(), Mock(), Mock()
    loop.target.return_value = (KEY, "F1")
    follow.status.return_value = {}
    monkeypatch.setattr(fa, "_evolve_loop", lambda: loop)
    monkeypatch.setattr(fa, "_idea_followup", lambda: follow)
    monkeypatch.setattr(fa, "_telegram_send", telegram.send)
    monkeypatch.setattr(fa, "_answer_callback", telegram.answer)
    monkeypatch.setattr(fa, "_edit_keyboard", telegram.edit)
    monkeypatch.setattr(fa, "_forward_to_memex", Mock(return_value=True))
    return loop, follow, telegram


def tap(verb: str, message_id: int = 9):
    return fa.telegram_webhook(request({"callback_query": {
        "id": "cb", "data": f"evolve1|{verb}|{KEY}|F1", "message": {"chat": {"id": 7}, "message_id": message_id},
    }}))


@pytest.mark.parametrize(("verb", "saved", "toast"), [
    ("known", "Already familiar", "Saved. I will skip ideas that you already know."),
    ("dismiss", "Not useful", "Saved. I will show fewer ideas like this."),
    ("skip", "Not useful after the details", "Saved. I will show fewer ideas like this."),
])
def test_feedback_buttons_answer_with_a_toast_and_remove_the_buttons(owner, verb, saved, toast):
    loop, _, telegram = owner
    loop.feedback.return_value = fa.IDEA_FEEDBACK_SAVED
    assert tap(verb).status_code == 200
    assert loop.feedback.call_args.args[:3] == (KEY, "F1", saved)
    telegram.answer.assert_called_once_with("cb", toast)
    telegram.edit.assert_called_once_with(7, 9, None)
    telegram.send.assert_not_called()


def test_tell_me_more_answers_first_then_sends_details_and_clears_the_card(owner):
    _, follow, telegram = owner
    order = Mock()
    telegram.answer.side_effect = lambda *args: order.answer(*args)
    follow.more.side_effect = lambda *args: (order.more(*args), {"status": "sent", "message_id": 10})[1]
    assert tap("more").status_code == 200
    assert order.mock_calls == [
        call.answer("cb", "Looking into it. This takes up to a minute."), call.more(KEY, "F1", TODAY.today()),
    ]
    telegram.edit.assert_called_once_with(7, 9, None)
    telegram.send.assert_not_called()


def test_a_second_tap_on_tell_me_more_only_shows_a_toast(owner):
    _, follow, telegram = owner
    follow.status.return_value = {"brief": {"status": "sent", "message_id": 10}}
    assert tap("more").status_code == 200
    follow.more.assert_not_called()
    assert "already sent the details" in telegram.answer.call_args.args[1]


def test_a_failed_tell_me_more_is_reported_and_not_retried_by_telegram(owner):
    _, follow, telegram = owner
    follow.more.side_effect = FollowUpError("invalid_model_brief")
    assert tap("more").status_code == 200
    assert "could not prepare the details" in telegram.send.call_args.args[1]


@pytest.mark.parametrize("verb", ["more", "issue"])
def test_a_lost_failure_notice_still_answers_200_so_telegram_does_not_repeat_paid_work(owner, verb):
    _, follow, telegram = owner
    getattr(follow, verb).side_effect = FollowUpError("invalid_model_brief")
    telegram.send.side_effect = fa.TelegramDeliveryError("Telegram delivery failed (ConnectError)")
    assert tap(verb, 10).status_code == 200
    assert getattr(follow, verb).call_count == 1


def test_an_uncertain_brief_tells_the_owner_it_is_sent_again(owner):
    _, follow, telegram = owner
    follow.status.return_value = {"brief": {"status": "uncertain", "lease_until": 0}}
    follow.more.return_value = {"status": "sent", "message_id": 10, "resent": True}
    assert tap("more").status_code == 200
    assert "sending them again" in telegram.answer.call_args.args[1]


def test_create_issue_turns_the_button_into_a_link(owner):
    _, follow, telegram = owner
    follow.issue.return_value = {"status": "created", "url": "https://github.com/example/mindVault/issues/7", "number": 7}
    assert tap("issue", 10).status_code == 200
    follow.issue.assert_called_once_with(KEY, "F1", 10, TODAY.today())
    telegram.edit.assert_called_once_with(7, 10, issue_button({"url": "https://github.com/example/mindVault/issues/7", "number": 7}))


def test_an_unconfirmed_issue_asks_the_owner_to_check_github(owner):
    _, follow, telegram = owner
    follow.issue.side_effect = FollowUpError("issue_unconfirmed")
    assert tap("issue", 10).status_code == 200
    assert "Check GitHub before you try again" in telegram.send.call_args.args[1]


def test_a_button_bound_to_another_message_does_nothing(owner):
    loop, follow, _ = owner
    loop.target.return_value = (KEY, "F2")
    assert tap("more").status_code == 503
    follow.more.assert_not_called()


def test_replying_tell_me_more_to_a_card_runs_details_instead_of_saving_feedback(owner):
    loop, follow, _ = owner
    follow.more.return_value = {"status": "sent", "message_id": 10}
    response = fa.telegram_webhook(request({"message": {
        "chat": {"id": 7}, "text": "Tell me more", "reply_to_message": {"message_id": 9},
    }}))
    assert response.status_code == 200
    follow.more.assert_called_once()
    loop.feedback.assert_not_called()


# --- Web research and GitHub wiring ------------------------------------------


@pytest.mark.parametrize("available", [True, False])
def test_idea_sources_add_open_tasks_as_anchors_and_ranking_terms(monkeypatch, available):
    loader = Mock(return_value={"sources": []})
    monkeypatch.setattr(fa, "load_sources", loader)
    monkeypatch.setattr(fa, "_briefing_prefs", lambda: ["weather", "loops"])
    monkeypatch.setattr(fa, "_fetch_open_loops", lambda: {"status": "available", "tasks": {"items": [
        {"title": "Build the garden shed", "next_action": "Compare the timber offers.", "group": "backlog"},
        {"title": "A later thing", "next_action": "Wait.", "group": "snoozed"},
        {"title": "Organize a fictional note - synthetic acceptance", "group": "backlog"},
    ]}} if available else {"status": "unavailable"})
    context = fa._evolve_sources(Mock(), "synthetic", "example/mindVault", {"known_revisions": {}, "scan_cursor": None})
    kwargs = loader.call_args.kwargs
    assert kwargs["sections"] == ["knowledge", "goals", "loops"]
    if available:
        assert [task["title"] for task in context["open_tasks"]] == ["Build the garden shed"]
        assert {"garden", "shed", "timber", "offer"} <= kwargs["relevance_terms"]
        assert not {"later", "synthetic", "fictional"} & kwargs["relevance_terms"]
    else:
        assert context["open_tasks"] == [] and kwargs["relevance_terms"] == frozenset()


def research_response(text="Public answer.", url="https://example.org/a"):
    annotation = SimpleNamespace(type="url_citation", url=url, title="Example")
    return SimpleNamespace(status="completed", tool_usage=None, output=[
        SimpleNamespace(type="reasoning"), SimpleNamespace(type="web_search_call"),
        SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", text=text, annotations=[annotation])]),
    ])


@pytest.fixture
def model(monkeypatch):
    client = Mock()
    client.with_options.return_value = client
    monkeypatch.setenv("MINDME_BRIEFING_MODEL", "gpt-6-luna")
    monkeypatch.setattr(fa, "_foundry", lambda: (None, client))
    monkeypatch.setattr(fa, "_http_client", Mock)
    return client


def test_web_research_sends_only_the_public_question_with_the_web_tool(model):
    model.responses.create.return_value = research_response()
    assert fa._research_idea(QUESTION) == {
        "text": "Public answer.", "citations": [{"url": "https://example.org/a", "title": "Example"}],
    }
    args = model.responses.create.call_args.kwargs
    assert args["tools"] == [{"type": "web_search"}] and args["store"] is False
    assert args["input"][1] == {"type": "message", "role": "user", "content": QUESTION}
    assert json.dumps(args["input"]).count("pilot") == 1


def test_a_research_outage_writes_the_brief_without_the_web(model):
    model.responses.create.side_effect = APITimeoutError(request=httpx.Request("POST", "https://synthetic.example"))
    assert fa._research_idea(QUESTION) is None


def test_the_brief_model_uses_a_strict_schema_and_no_tools(model):
    model.responses.create.return_value = SimpleNamespace(
        status="completed", output_text=json.dumps(BRIEF), incomplete_details=None,
        output=[SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", text=json.dumps(BRIEF))])],
        usage=None,
    )
    packet = {"idea": {"title": "T"}, "notes": [], "research": {"text": "R", "sources": [{"number": 1}]}}
    assert fa._generate_idea_brief(packet) == BRIEF
    args = model.responses.create.call_args.kwargs
    assert "tools" not in args and args["store"] is False
    assert args["text"]["format"]["strict"] is True
    assert args["text"]["format"]["schema"]["properties"]["practices"]["items"]["properties"]["source"]["enum"] == [0, 1]
    assert args["input"][0]["content"].startswith(fa.TELEGRAM_VOICE)


def github(monkeypatch, handler):
    monkeypatch.setattr(fa, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_issue_creation_uses_the_idea_label_and_checks_the_receipt(monkeypatch):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(201, json={"number": 7, "html_url": "https://github.com/example/mindVault/issues/7"})

    github(monkeypatch, handler)
    assert fa._create_idea_issue("example/mindVault", "synthetic", "Idea: T", "Body") == {
        "url": "https://github.com/example/mindVault/issues/7", "number": 7,
    }
    assert seen == [{"title": "Idea: T", "body": "Body", "labels": ["idea"]}]


@pytest.mark.parametrize(("status", "code"), [(502, "issue_unconfirmed"), (422, "issue_rejected")])
def test_a_github_error_is_uncertain_or_rejected_never_success(monkeypatch, status, code):
    github(monkeypatch, lambda req: httpx.Response(status, json={}))
    with pytest.raises(FollowUpError, match=code):
        fa._create_idea_issue("example/mindVault", "synthetic", "Idea: T", "Body")


def test_a_wrong_issue_link_in_the_receipt_is_not_trusted(monkeypatch):
    github(monkeypatch, lambda req: httpx.Response(201, json={"number": 7, "html_url": "https://evil.example/7"}))
    with pytest.raises(FollowUpError, match="issue_unconfirmed"):
        fa._create_idea_issue("example/mindVault", "synthetic", "Idea: T", "Body")


def test_an_earlier_issue_is_found_by_its_exact_marker(monkeypatch):
    issues = [
        {"number": 8, "html_url": "https://github.com/example/mindVault/issues/8", "body": "<!-- mindme-idea:x:F1:other -->"},
        {"number": 9, "html_url": "https://github.com/example/mindVault/issues/9", "body": "<!-- mindme-idea:x:F1:abc -->\nBody"},
    ]
    github(monkeypatch, lambda req: httpx.Response(200, json=issues))
    assert fa._find_idea_issue("example/mindVault", "synthetic", "mindme-idea:x:F1:abc") == {
        "url": "https://github.com/example/mindVault/issues/9", "number": 9,
    }
    assert fa._find_idea_issue("example/mindVault", "synthetic", "mindme-idea:x:F1:none") is None
