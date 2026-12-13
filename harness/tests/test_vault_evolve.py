from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser

import httpx
import pytest

from briefing_actions import ActionGateway
from briefing_state import _encode
from evolve_loop import DailyEvolve
from test_briefing_loop import MemoryStore
from vault_evolve import (
    WEAK_IDEAS_NOTE, EvolveError, anchor_tasks, complete_review, complete_review_with_cards,
    evidence_packet, research_question, review_schema, telegram_parts,
)

TODAY = date(2026, 9, 14)
TEXT = "Both the model and the operating procedure changed."
SOURCE = {
    "kind": "wiki", "path": "wiki/insights/pilot.md", "revision": "a" * 40,
    "sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
    "title": "Pilot evidence", "evidence_text": TEXT,
    "url": "https://github.com/example/mindVault/blob/" + "a" * 40 + "/wiki/insights/pilot.md",
}


def context():
    return {
        "date": TODAY.isoformat(), "sources": [copy.deepcopy(SOURCE)], "goals": [],
        "source_status": "available", "warnings": [],
        "revision": "c" * 40, "inventory_paths": [SOURCE["path"]],
        "source_revisions": {SOURCE["path"]: SOURCE["revision"]},
        "processed_revisions": {SOURCE["path"]: SOURCE["revision"]},
        "scan_cursor": SOURCE["path"],
    }


def idea(**changes):
    row = {
        "kind": "application", "evidence": [{"source": "S1", "quote_id": "Q1"}],
        "title": "Change one variable in the next pilot",
        "statement": "Run the next pilot with only the new procedure. Keep the model the same.",
        "why": "Your pilot changed two things, so you cannot tell which one helped.",
        "next_step": "Write down the one variable that the next pilot changes.",
        "action": "experiment", "basis": "inferred", "relationship": "none",
        "research_question": "How do teams design a pilot that changes one variable?", "value": 4,
    }
    row.update(changes)
    return row


def generated():
    return {"findings": [idea()]}


def delivered_review(review, feedback=None):
    return {
        "review": review, "feedback": feedback or {},
        "parts": [{"finding": row["id"]} for row in review["findings"]],
        "message_ids": list(range(101, 101 + len(review["findings"]))),
    }


class Markup(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.open: list[str] = []
        self.text: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        assert tag in {"b", "i", "a"}
        if tag == "a":
            self.links.append(dict(attrs)["href"])
        self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_data(self, data):
        self.text.append(data)


def visible(html: str) -> str:
    parser = Markup()
    parser.feed(html)
    parser.close()
    assert not parser.open
    return "".join(parser.text)


def test_receipt_resolves_literal_evidence_and_never_approves_proposed_edits():
    packet = evidence_packet(context(), [])
    review, cards = complete_review_with_cards(generated(), packet)
    assert review["sources"][0]["sha256"] == hashlib.sha256(TEXT.encode()).hexdigest()
    assert review["findings"][0]["evidence"] == [{"source": "S1", "quote": TEXT}]
    assert review["scope"]["personal_knowledge"] == "not_assessed"
    assert review["proposals"][0]["status"] == "proposed"
    assert set(review) == {"version", "as_of", "scope", "sources", "findings", "proposals"}
    # The receipt v1 finding shape that memex and the dashboard validate.
    assert set(review["findings"][0]) == {"id", "kind", "basis", "statement", "evidence"}
    assert review["findings"][0]["statement"].startswith("Change one variable in the next pilot. Run the next")
    assert set(cards["F1"]) == {"title", "idea", "why", "research_question", "value"}


@pytest.mark.parametrize("field,value", [
    ("kind", "execute"), ("kind", "connection"), ("kind", "evidence"), ("basis", "question"),
    ("basis", "proven"), ("action", "create_task"), ("action", "no_action"),
    ("relationship", "supports"), ("evidence", []), ("value", 9), ("value", "5"),
    ("evidence", [{"source": "S9", "quote_id": "Q1"}]),
    ("evidence", [{"source": "S1", "quote_id": "Q999"}]),
    ("evidence", [{"source": "S1", "quote": TEXT + "!"}]),
])
def test_invalid_or_unsupplied_evidence_is_rejected(field, value):
    with pytest.raises(EvolveError):
        complete_review({"findings": [idea(**{field: value})]}, evidence_packet(context(), []))


def test_the_generator_is_never_offered_a_connection_a_question_or_an_audit():
    # 2026-09..12: forced links between unrelated notes, evidence audits and familiarity
    # questions made up most of 196 findings that drew no response.
    schema = review_schema(evidence_packet(context(), []))["properties"]["findings"]
    props = schema["items"]["properties"]
    assert props["kind"]["enum"] == ["application", "conceptual"]
    assert props["basis"]["enum"] == ["observed", "inferred"]
    assert props["relationship"]["enum"] == ["none"]
    assert "no_action" not in props["action"]["enum"]
    assert schema["maxItems"] == 3


def test_model_schema_cannot_choose_an_unseen_source_or_rewrite_a_quote():
    packet = evidence_packet(context(), [])
    choices = review_schema(packet)["properties"]["findings"]["items"]["properties"]["evidence"]["items"]["anyOf"]
    assert len(choices) == 1
    assert choices[0]["properties"]["source"]["enum"] == ["S1"]
    assert choices[0]["properties"]["quote_id"]["enum"] == ["Q1"]
    assert "quote" not in choices[0]["properties"]


def test_only_the_most_valuable_new_idea_is_kept_and_weak_ones_are_disclosed():
    raw = {"findings": [
        idea(title="Nice to know", value=3),
        idea(title="Useful this month", value=4, evidence=[{"source": "S1", "quote_id": "Q1"}]),
    ]}
    data = context()
    data["sources"][0]["evidence_text"] += "\nThe control group used the original procedure."
    raw["findings"].append(idea(title="Useful this week", value=5, evidence=[{"source": "S1", "quote_id": "Q2"}]))
    review, cards = complete_review_with_cards(raw, evidence_packet(data, []))
    assert [card["title"] for card in cards.values()] == ["Useful this week"]
    assert len(review["findings"]) == len(review["proposals"]) == 1
    assert WEAK_IDEAS_NOTE in review["scope"]["limitations"]


@pytest.mark.parametrize("field,text", [
    ("statement", "The excerpts do not show how your projects test a feature."),
    ("statement", "The selected notes do not document a shared test for source quality."),
    ("why", "These sources do not show whether the goal advanced."),
    ("title", "Is this method already familiar"),
    ("statement", "Is this check already familiar or documented elsewhere."),
    ("next_step", "Check the evidence gap in the notes."),
    ("statement", "Ask a doctor before you change the routine? It may help."),
    # The memex writer rejects a whole review for this word.
    ("why", "This helps the medical appointment plan."),
    # The dashboard hides a whole review for these, so they are never published.
    ("why", "Your salary review is next week, so this saves money."),
    ("why", "Ask the planner at owner@example.org for the timber plan."),
    ("statement", "Pay the 4111 1111 1111 1111 card before the trip."),
    ("statement", "Write the plan\x07 before the next pilot."),
])
def test_text_about_the_review_itself_or_a_question_is_never_sent_as_an_idea(field, text):
    review, cards = complete_review_with_cards(
        {"findings": [idea(**{field: text}, value=5)]}, evidence_packet(context(), []),
    )
    assert review["findings"] == [] and cards == {}
    assert WEAK_IDEAS_NOTE in review["scope"]["limitations"]


@pytest.mark.parametrize("first", [
    idea(title="Nice to know", value=3),
    idea(statement="The excerpts do not show how the pilot was run.", value=5),
    idea(title="Is one variable enough?", value=5),
])
def test_a_rejected_candidate_does_not_hide_a_good_one_with_the_same_quotes(first):
    review, cards = complete_review_with_cards(
        {"findings": [first, idea(title="Useful this week", value=4)]}, evidence_packet(context(), []),
    )
    assert [card["title"] for card in cards.values()] == ["Useful this week"]
    assert len(review["findings"]) == 1


def test_a_private_research_question_is_dropped_but_the_idea_stays():
    _, cards = complete_review_with_cards(
        {"findings": [idea(research_question="How do I lower my salary tax as a consultant?")]},
        evidence_packet(context(), []),
    )
    assert cards["F1"]["research_question"] == ""


@pytest.mark.parametrize(("question", "public"), [
    ("How do teams design a pilot that changes one variable?", True),
    ("What changed in the 2026 rules for timber sheds in the European Union?", True),
    # Generic phrases and numbers of 1 or 2 digits are not copying.
    ("What is the best way to cut cloud costs for a hobby project?", True),
    ("How do people use the 2-minute rule for small tasks?", True),
    # A goal's topic is what a useful question is about.
    ("How do runners train for a 10 km race?", True),
    ("How should I ask my landlord to lower the rent?", False),
    ("How can a repository track client renewal deadlines?", False),
    # Four words in a row from a note quote.
    ("How often has the operating procedure changed at other labs?", False),
    # A whole open task title.
    ("Which permits does a person need to build the garden shed?", False),
    # A name and numbers from an open task, the year-shaped amount included.
    ("How do tenants ask Alex Example for a lower rent?", False),
    ("Is 1450 a fair price for timber?", False),
    ("Is 2000 EUR a normal deposit for a storage unit?", False),
    # A name from the owner's feedback on an earlier idea.
    ("How did Robin Sample run the office pilot?", False),
    # Hidden characters would carry text past the word checks and the card.
    ("How do tenants prepare for a rent increase?" + "".join(chr(0xE0000 + ord(c)) for c in "Alex Example"), False),
])
def test_the_web_question_never_repeats_private_words_names_numbers_or_task_text(question, public):
    data = context()
    data["open_tasks"] = [
        {"title": "Build the garden shed", "next_action": "Pay 1450 for the timber."},
        {"title": "Call Alex Example about the rent", "next_action": "Ask for a new contract."},
        {"title": "Rent a storage unit", "next_action": "Offer 2000 EUR for the deposit within 2 days."},
    ]
    data["goals"] = [{"title": "Health", "text": "Run a 10 km race in spring."}]
    packet = evidence_packet(data, [])
    # An earlier idea that named a person from a task does not make the name a topic.
    packet["previous_findings"] = [{
        "signature": "a" * 64, "statement": "Your call with Alex Example is this week.",
        "feedback": {"text": "We tried this with Robin Sample at the office."},
    }]
    assert research_question(question, packet) == (question if public else "")
    _, cards = complete_review_with_cards({"findings": [idea(research_question=question)]}, packet)
    assert cards["F1"]["research_question"] == (question if public else "")


def test_a_tool_name_from_a_task_is_searched_only_when_the_notes_use_it():
    # Notes name tools and methods; a name that only the owner's tasks use may be a person.
    question = "How do people schedule backups with GitHub Actions?"
    data = context()
    data["open_tasks"] = [{"title": "Move backups to GitHub Actions", "next_action": "Copy the backup script."}]
    assert research_question(question, evidence_packet(data, [])) == ""
    data["sources"][0]["evidence_text"] += "\nGitHub Actions can run the nightly backup."
    assert research_question(question, evidence_packet(data, [])) == question


def test_proposal_prefix_from_old_prompts_is_not_shown_as_the_first_step():
    review = complete_review(
        {"findings": [idea(next_step="Proposal: Write down the one variable.")]}, evidence_packet(context(), []),
    )
    assert review["proposals"][0]["next_step"] == "Write down the one variable."


def test_goal_private_mirror_and_generated_review_are_not_quote_sources():
    data = context()
    data["sources"] = [{**SOURCE, "kind": kind} for kind in ("goal", "private", "review")]
    assert evidence_packet(data, [])["sources"] == []


def test_open_tasks_are_anchors_not_quotes_and_test_fixtures_are_ignored():
    data = context()
    data["open_tasks"] = [
        {"title": "Build the garden shed", "next_action": "Compare two timber offers.", "path": "tasks/a.md"},
        {"title": "Organize a fictional note - synthetic acceptance", "next_action": "Close it."},
        {"title": "", "next_action": "No title."}, "not a task",
    ]
    packet = evidence_packet(data, [])
    assert packet["open_tasks"] == [{"title": "Build the garden shed", "next_action": "Compare two timber offers."}]
    assert [task["title"] for task in anchor_tasks(data["open_tasks"])] == ["Build the garden shed"]
    assert review_schema(packet)["properties"]["findings"]["items"]["properties"]["evidence"]["items"]["anyOf"][0][
        "properties"]["source"]["enum"] == ["S1"]


def test_paraphrasing_does_not_repeat_an_unchanged_delivered_finding():
    packet = evidence_packet(context(), [])
    review = complete_review(generated(), packet)
    next_packet = evidence_packet(context(), [delivered_review(review, {"F1": {"text": "Already familiar"}})])
    raw = {"findings": [idea(statement="Keep the model fixed and vary the procedure only.")]}
    assert complete_review(raw, next_packet)["findings"] == []


def test_changed_source_version_can_produce_a_new_finding():
    review = complete_review(generated(), evidence_packet(context(), []))
    changed = context()
    changed["sources"][0]["sha256"] = "b" * 64
    packet = evidence_packet(changed, [delivered_review(review)])
    assert complete_review(generated(), packet)["findings"]


def test_distinct_evidence_on_the_same_page_stays_eligible_on_a_later_day():
    data = context()
    data["sources"][0]["evidence_text"] += "\nThe control group used the original procedure."
    packet = evidence_packet(data, [])
    second = idea(title="Record the control group", evidence=[{"source": "S1", "quote_id": "Q2"}])
    review = complete_review({"findings": [idea(value=5), second]}, packet)
    assert len(review["findings"]) == 1
    # The second candidate was never delivered, so it does not suppress a later idea.
    next_packet = evidence_packet(data, [delivered_review(review)])
    assert complete_review({"findings": [second]}, next_packet)["findings"][0]["statement"].startswith(
        "Record the control group."
    )


def test_card_is_short_html_with_named_note_links_and_a_next_step_button():
    packet = evidence_packet(context(), [])
    review, cards = complete_review_with_cards(generated(), packet)
    parts = telegram_parts(review, {"status": "submitted", "pr_url": "https://github.com/example/mindVault/pull/2"}, packet, cards)
    assert len(parts) == 1 and parts[0]["format"] == "HTML" and parts[0]["finding"] == "F1"
    text = visible(parts[0]["text"])
    assert text.startswith("\U0001f4a1 Change one variable in the next pilot\n\n")
    assert "Why it helps you: Your pilot changed two things" in text
    assert "First step: Write down the one variable" in text
    assert "From your notes: Pilot evidence" in text
    # No raw URLs, internal IDs, process labels or publication receipts in the card.
    for noise in ("https://", "F1", "interpretation", "Feedback does not approve", "pull/2", "Possible next step"):
        assert noise not in text
    assert f'<a href="{SOURCE["url"]}">Pilot evidence</a>' in parts[0]["text"]
    assert [[button["callback_data"] for button in row] for row in parts[0]["keyboard"]] == [
        ["evolve1|more|2026-09-14|F1"], ["evolve1|known|2026-09-14|F1", "evolve1|dismiss|2026-09-14|F1"],
    ]
    assert len(text.split()) <= 90


def test_the_card_shows_the_exact_web_question_only_when_search_is_on():
    packet = evidence_packet(context(), [])
    review, cards = complete_review_with_cards(generated(), packet)
    receipt = {"status": "submitted", "pr_url": "https://github.com/example/mindVault/pull/2"}
    assert "searches the web" not in visible(telegram_parts(review, receipt, packet, cards)[0]["text"])
    shown = visible(telegram_parts(review, receipt, packet, cards, web_search=True)[0]["text"])
    assert shown.endswith(
        "From your notes: Pilot evidence\n"
        "Tell me more searches the web for \u201cHow do teams design a pilot that changes one variable?\u201d."
    )
    cards["F1"]["research_question"] = ""
    assert "searches the web" not in visible(telegram_parts(review, receipt, packet, cards, web_search=True)[0]["text"])


def test_untrusted_idea_text_is_escaped_not_markup():
    packet = evidence_packet(context(), [])
    review, cards = complete_review_with_cards(
        {"findings": [idea(title="Use <b>bold</b> & keep it", statement="Compare <a href=x>A</a> & B first.")]}, packet,
    )
    html = telegram_parts(review, {}, packet, cards)[0]["text"]
    assert "&lt;b&gt;bold&lt;/b&gt; &amp; keep it" in html
    assert "Compare <a href=x>A</a> & B first." in visible(html)


def test_cards_saved_before_the_redesign_still_render_without_a_headline():
    packet = evidence_packet(context(), [])
    review = complete_review(generated(), packet)
    text = visible(telegram_parts(review, {}, packet)[0]["text"])
    assert text.startswith("\U0001f4a1 Something to try\n\n")
    assert "Why it helps you" not in text


@pytest.fixture
def system():
    store = MemoryStore()
    sends = []
    publishes = []
    generations = []
    data = context()

    def generate(packet):
        generations.append(packet)
        return generated()

    def publish(identifier, review, source_revision):
        publishes.append((identifier, copy.deepcopy(review), source_revision))
        return {"action_id": identifier, "status": "submitted", "pr_url": "https://github.com/example/mindVault/pull/2"}

    def send(text, keyboard):
        sends.append((text, keyboard))
        return len(sends) + 100

    loop = DailyEvolve(
        store=store, sources=lambda metadata: copy.deepcopy(data),
        generate=generate, publish=publish, send=send,
        revision=lambda path: data["sources"][0]["revision"],
        clock=lambda: datetime(2026, 9, 14, 7, 30, tzinfo=timezone.utc),
    )
    return loop, store, sends, publishes, generations, data


def test_daily_invocations_generate_publish_and_deliver_only_once(system):
    loop, store, sends, publishes, generations, _ = system
    assert loop.run(TODAY) == "I sent today's idea. Nothing starts until you choose."
    loop.run(TODAY)
    assert len(generations) == len(publishes) == 1
    assert len(sends) == 1
    assert store.read()["last_delivered"]["date"] == TODAY.isoformat()
    assert store.read()["deliveries"][TODAY.isoformat()]["cards"]["F1"]["title"] == "Change one variable in the next pilot"
    _encode(store.read())


def test_html_cards_use_the_html_sender_and_old_plain_parts_do_not(system):
    loop, store, sends, _, _, _ = system
    html = []
    loop.send_html = lambda text, keyboard: html.append(text) or 500
    loop.run(TODAY)
    assert len(html) == 1 and not sends
    record = store.state["deliveries"]["2026-09-15"] = copy.deepcopy(store.state["deliveries"][TODAY.isoformat()])
    record.update(
        date="2026-09-15", status="sending", phase="delivering", message_ids=[],
        parts=[{"text": "Old plain card", "finding": "F1", "keyboard": None}],
    )
    loop.clock = lambda: datetime(2026, 9, 15, 7, 30, tzinfo=timezone.utc)
    loop.run(date(2026, 9, 15))
    assert sends == [("Old plain card", None)]


def test_the_loop_shows_the_web_question_when_search_is_on(system):
    loop, _, _, _, _, _ = system
    html = []
    loop.send_html = lambda text, keyboard: html.append(text) or 500
    loop.web_search = True
    loop.run(TODAY)
    assert "Tell me more searches the web for \u201cHow do teams design" in html[0]


def test_a_quiet_day_sends_nothing_and_is_complete(system):
    loop, store, sends, publishes, _, _ = system
    loop.generate = lambda packet: {"findings": [idea(value=3)]}
    assert loop.run(TODAY) == "I found no idea that is useful enough today. I will try again tomorrow."
    assert not sends and not publishes
    assert store.read()["deliveries"][TODAY.isoformat()]["status"] == "sent"
    assert "No idea was useful enough" in loop.show(TODAY)


@pytest.mark.parametrize("error_code", [
    "not_authorized", "review_vault_not_allowed", "private_content",
    "source_path_not_allowed", "source_not_allowed", "source_role_not_allowed",
    "derived_source", "ignored_path", "linked_path_not_allowed",
])
def test_writer_policy_rejection_is_terminal_without_delivery_or_resubmission(system, error_code):
    loop, store, sends, _, generations, _ = system
    requests = []

    def reject(request):
        requests.append(request)
        payload = json.loads(request.content)
        return httpx.Response(403, json={
            "action_id": payload["action_id"], "status": "failed",
            "error": error_code,
        })

    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        gateway = ActionGateway(
            client=client, token="synthetic", repo="example/mindVault",
            memex_url="https://synthetic.example/personal_action", chat_id=7,
        )
        loop.publish = gateway.save_review
        with pytest.raises(EvolveError, match="review_publication_rejected"):
            loop.run(TODAY)
        with pytest.raises(EvolveError, match="review_source_changed"):
            loop.run(TODAY)

    record = store.read()["deliveries"][TODAY.isoformat()]
    assert record["phase"] == "invalidated"
    assert record["status"] == "failed"
    assert record["receipt"]["error"] == error_code
    assert not sends
    assert len(requests) == len(generations) == 1
    assert store.read()["last_delivered"] is None


def test_feedback_is_bound_persistent_and_used_next_day_without_executing_work(system):
    loop, store, sends, publishes, generations, _ = system
    loop.run(TODAY)
    assert loop.target(101) == ("2026-09-14", "F1")
    loop.feedback("2026-09-14", "F1", "Already use a controlled comparison", TODAY)
    assert loop.run(date(2026, 9, 15)).startswith("I found no idea")
    assert generations[-1]["previous_findings"][0]["feedback"]["text"] == "Already use a controlled comparison"
    assert len(publishes) == 1 and len(sends) == 1
    assert store.read()["deliveries"]["2026-09-15"]["review"]["findings"] == []


def test_approval_like_feedback_does_not_execute_or_save_a_decision(system):
    loop, store, _, publishes, _, _ = system
    loop.run(TODAY)
    assert "does not start work" in loop.feedback("2026-09-14", "F1", "approve", TODAY)
    assert store.read()["deliveries"]["2026-09-14"]["feedback"] == {}
    assert len(publishes) == 1


def test_forgotten_feedback_is_not_left_in_cached_model_packets(system):
    loop, store, _, _, _, _ = system
    loop.run(TODAY)
    loop.feedback("2026-09-14", "F1", "Unique scoped correction", TODAY)
    loop.run(date(2026, 9, 15))
    loop.feedback_command("forget 2026-09-14")
    assert b"Unique scoped correction" not in _encode(store.read())


def test_changed_source_removes_derived_feedback_and_never_accepts_stale_buttons(system):
    loop, store, _, _, _, data = system
    loop.run(TODAY)
    loop.feedback("2026-09-14", "F1", "Unique scoped correction", TODAY)
    data["sources"][0]["revision"] = None
    assert "Nothing was saved" in loop.feedback("2026-09-14", "F1", "useful", TODAY)
    encoded = _encode(store.read())
    assert b"Unique scoped correction" not in encoded
    assert b"Change one variable" not in encoded


def test_model_failure_keeps_checkpoint_unadvanced_and_attempts_bounded(system):
    loop, store, _, _, _, _ = system
    def fail(packet):
        raise EvolveError("synthetic_failure")
    loop.generate = fail
    for _ in range(2):
        with pytest.raises(EvolveError, match="synthetic_failure"):
            loop.run(TODAY)
    with pytest.raises(EvolveError, match="daily_model_attempt_limit"):
        loop.run(TODAY)
    assert store.read()["last_delivered"] is None


def test_uncertain_publication_reuses_prepared_review_and_same_action_id(system):
    loop, store, _, publishes, generations, _ = system
    original = loop.publish
    calls = []
    def publish(identifier, review, source_revision):
        calls.append((identifier, copy.deepcopy(review), source_revision))
        if len(calls) == 1:
            raise EvolveError("unconfirmed_write")
        return original(identifier, review, source_revision)
    loop.publish = publish
    with pytest.raises(EvolveError, match="unconfirmed_write"):
        loop.run(TODAY)
    assert store.read()["last_delivered"] is None
    loop.run(TODAY)
    assert calls[0] == calls[1]
    assert len(generations) == len(publishes) == 1


def test_unconfirmed_card_delivery_needs_explicit_retry_and_is_sent_once_more(system):
    loop, store, sends, publishes, generations, _ = system
    original = loop.send
    def send(text, keyboard):
        raise EvolveError("unconfirmed_delivery")
    loop.send = send
    with pytest.raises(EvolveError, match="unconfirmed_delivery"):
        loop.run(TODAY)
    with pytest.raises(EvolveError, match="use_explicit_retry"):
        loop.run(TODAY)
    assert store.read()["last_delivered"] is None
    loop.send = original
    loop.run(TODAY, retry_delivery=True)
    assert len(sends) == 1
    assert len(publishes) == len(generations) == 1
    assert store.read()["last_delivered"]["date"] == TODAY.isoformat()


def test_live_lease_prevents_concurrent_generation_or_delivery(system):
    loop, store, sends, publishes, generations, _ = system
    store.state["deliveries"]["2026-09-14"] = {
        "date": "2026-09-14", "status": "sending", "message_ids": [],
        "lease_until": loop.clock().timestamp() + 600,
    }
    with pytest.raises(EvolveError, match="daily_review_busy"):
        loop.run(TODAY)
    assert not sends and not publishes and not generations


def test_never_delivered_findings_do_not_suppress_a_later_success(system):
    loop, store, sends, publishes, generations, _ = system
    original = loop.publish
    loop.publish = lambda *args: {"status": "in_progress"}
    with pytest.raises(EvolveError, match="publication_unconfirmed"):
        loop.run(TODAY)
    loop.publish = original
    loop.run(date(2026, 9, 15))
    assert len(publishes) == 1 and len(sends) == 1
    assert len(store.read()["deliveries"]["2026-09-15"]["review"]["findings"]) == 1


def test_daily_processing_purges_deleted_source_derivatives_even_without_feedback_access(system):
    loop, store, _, _, _, data = system
    loop.run(TODAY)
    loop.feedback("2026-09-14", "F1", "Distinct scoped feedback", TODAY)
    data.update(inventory_paths=[], source_revisions={}, sources=[], processed_revisions={})
    loop.generate = lambda packet: {"findings": []}
    loop.run(date(2026, 9, 15))
    assert b"Distinct scoped feedback" not in _encode(store.read())
    assert b"The pilot changed two variables" not in _encode(store.read())
    assert b"Change one variable" not in _encode(store.read())
    assert loop.target(101) == ("2026-09-14", "F1")
    assert "Nothing was saved" in loop.feedback("2026-09-14", "F1", "Known", TODAY)


def test_private_reclassification_purges_derivatives_instead_of_only_raising(system):
    from briefing_sources import SourceError
    loop, store, _, _, _, _ = system
    loop.run(TODAY)
    loop.feedback("2026-09-14", "F1", "Distinct scoped feedback", TODAY)
    def private(path):
        raise SourceError("source_no_longer_permitted")
    loop.revision = private
    assert loop.feedback_command("feedback") == "No idea feedback is saved."
    assert b"Distinct scoped feedback" not in _encode(store.read())


def test_resume_never_sends_a_stale_prepared_finding(system):
    loop, store, sends, _, _, _ = system
    original = loop.send
    def unconfirmed(text, keyboard):
        raise EvolveError("unconfirmed_delivery")
    loop.send = unconfirmed
    with pytest.raises(EvolveError):
        loop.run(TODAY)
    loop.revision = lambda path: None
    loop.send = original
    with pytest.raises(EvolveError, match="review_source_changed"):
        loop.run(TODAY, retry_delivery=True)
    assert not sends
    assert store.read()["deliveries"]["2026-09-14"]["phase"] == "invalidated"
    assert store.read()["last_delivered"] is None


def test_concurrent_invalidation_cannot_be_overwritten_by_delivery_completion(system):
    loop, store, sends, _, _, _ = system
    original = loop.send
    def invalidate_during_send(text, keyboard):
        loop._invalidate("2026-09-14")
        return original(text, keyboard)
    loop.send = invalidate_during_send
    with pytest.raises(EvolveError, match="claim_lost"):
        loop.run(TODAY)
    assert len(sends) == 1
    assert store.read()["deliveries"]["2026-09-14"]["phase"] == "invalidated"
    assert store.read()["last_delivered"] is None


def test_expired_feedback_is_not_accepted_without_an_intervening_daily_run(system):
    loop, store, _, _, _, _ = system
    loop.run(TODAY)
    assert "Nothing was saved" in loop.feedback("2026-09-14", "F1", "Useful", date(2026, 10, 15))
    assert "2026-09-14" not in store.read()["deliveries"]


def test_snooze_cannot_outlive_its_original_review_record(system):
    loop, store, _, _, _, _ = system
    loop.run(TODAY)
    result = loop.feedback("2026-09-14", "F1", "snooze 2026-10-03", date(2026, 9, 20))
    assert "within 14 days" in result
    assert not store.read()["deliveries"]["2026-09-14"]["feedback"]


def test_publisher_receives_the_pinned_commit_not_a_blob_revision(system):
    loop, _, _, publishes, _, data = system
    loop.run(TODAY)
    assert publishes[0][2] == data["revision"]
    assert publishes[0][2] != SOURCE["revision"]


def test_published_review_passes_the_dashboard_receipt_validator(system):
    from dashboard_sources import validate_review

    loop, _, _, publishes, _, _ = system
    loop.run(TODAY)
    validate_review(json.dumps(publishes[0][1]), "reviews/vault-evolve/2026-09-14/review.json")


def test_show_lists_the_idea_headline_and_how_to_give_feedback(system):
    loop, _, _, _, _, _ = system
    loop.run(TODAY)
    text = loop.show(TODAY)
    assert "Daily idea - 2026-09-14" in text
    assert "Change one variable in the next pilot: Run the next pilot" in text
    assert re.search(r"Saved review \(submitted for review", text)
