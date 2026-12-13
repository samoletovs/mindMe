"""Bounded cloud adapter for the shared vault-evolve review receipt, version 1.

Since 2026-12-13 the daily review proposes at most one idea: a specific, small action
that helps an active goal or project. It replaced a review of connections and evidence
gaps that drew no owner response in its last 29 delivered cards (docs/vault-evolve.md).
The published receipt keeps the v1 shape that memex and the dashboard validate. The
idea's headline, reason and public research question stay in mindMe's private state
as a "card".
"""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from typing import Any

from briefing_plan import PlanError, fingerprint, safe_text
from briefing_sources import _REVIEW_SENSITIVE_CONTENT, _SENSITIVE_CONTENT
from briefing_state import _SECRET
from knowledge_plan import KnowledgeError, public_knowledge_question
from telegram_format import escape, github_link, units

MAX_SOURCES = 12
# The receipt v1 limit that memex and the dashboard still enforce for old reviews.
MAX_FINDINGS = 3
MAX_CANDIDATES = 3
MIN_IDEA_VALUE = 4
MAX_TITLE = 80
MAX_IDEA = 400
MAX_WHY = 200
MAX_STEP = 240
KINDS = ["maintenance", "conceptual", "evidence", "application", "connection"]
IDEA_KINDS = ["application", "conceptual"]
RELATIONSHIPS = ["supports", "contradicts", "extends", "duplicates", "applies_to"]
ACTIONS = ["curate", "research", "experiment", "remind", "explain", "no_action"]
IDEA_ACTIONS = ["experiment", "research", "curate", "remind", "explain"]
BASIS_LABELS = {"observed": "from the source", "inferred": "interpretation", "question": "open question"}
QUESTION = "Which one idea from the selected mindVault notes can help an active goal or project now, with a small first step?"
WEAK_IDEAS_NOTE = "Some candidate ideas were left out because they were vague, repeated or not useful enough."
# Cards from before 2026-12-13 have no saved headline.
LEGACY_TITLES = {
    "maintenance": "Note to update", "conceptual": "Idea to explore",
    "evidence": "Evidence to check", "application": "Something to try",
    "connection": "Related ideas",
}
_FIELDS = {
    "kind", "evidence", "title", "statement", "why", "next_step", "action",
    "basis", "relationship", "research_question", "value",
}
# The failure the redesign removes: text about the review's own inputs, not an idea.
_META = re.compile(
    r"(?i)\b(?:"
    r"(?:the|these|this|selected|supplied)\s+excerpts?"
    r"|(?:the|these|selected|supplied)\s+(?:notes|sources)\s+(?:do|does|did)\s+not"
    r"|selected\s+(?:notes|sources)|this\s+(?:review|packet|selection)"
    r"|not\s+documented|documented\s+elsewhere|evidence\s+gaps?|already\s+familiar"
    r"|(?:is|are)\s+(?:this|that|it|these|you)\s+(?:\w+\s+){0,2}(?:familiar|known|in\s+use)"
    r")\b"
)
_STEP_PREFIX = re.compile(r"(?i)^\s*(?:proposal|next step|first step)\s*:\s*")
_TEST_TASK = re.compile(r"(?i)\b(?:synthetic|fictional|smoke test|acceptance test)\b")
_WORD = re.compile(r"[^\W_]+(?:[-/.'\u2019][^\W_]+)*")
# Copying this many words in a row from the owner's text is copying, not a shared topic.
COPIED_WORDS = 4
# Words that a copied run does not count, so generic phrases such as "the best way to"
# are not copying. Numbers of 1 or 2 digits count as common words too.
_COMMON = frozenset(
    "a about after all also an and any are as at be been before best better between both but "
    "by can could did do does doing done each every few for from get gets good had has have "
    "help helps how i if in into is it its just keep kind know like make makes many may more "
    "most much need needs new no not of on one only or other others out over people person "
    "plan should simple small so some start such team teams than that the their them then "
    "there these they thing things this those through time to too two up use used uses using "
    "very want was way ways we well were what when where which who why will with without work "
    "works would you your".split()
)


class EvolveError(RuntimeError):
    """Content-free review failure code."""


def anchor_tasks(tasks: object) -> list[dict[str, Any]]:
    """Open tasks an idea can serve. Test fixtures in the owner's task list are not work."""
    if not isinstance(tasks, list):
        return []
    return [
        task for task in tasks
        if isinstance(task, dict) and isinstance(task.get("title"), str) and task["title"].strip()
        and not _TEST_TASK.search(task["title"])
    ]


def evidence_packet(context: dict[str, Any], previous: list[dict[str, Any]]) -> dict[str, Any]:
    """Select only permitted knowledge, never the private mirror or generated reports."""
    sources = []
    remaining_quote_chars = 9000
    for source in context.get("sources", []):
        if source.get("kind") not in {"note", "wiki", "research", "idea", "project"}:
            continue
        if not re.fullmatch(r"[a-f0-9]{64}", source.get("sha256", "")):
            raise EvolveError("missing_byte_evidence")
        text = source.get("evidence_text")
        if not isinstance(text, str) or len(text) > 1500:
            raise EvolveError("invalid_evidence_excerpt")
        quotes = []
        for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
            if (
                10 <= len(line) <= min(500, remaining_quote_chars)
                and not line.lstrip().startswith(("#", "<!--", "|--"))
                and len(quotes) < 6
            ):
                quotes.append(line)
                remaining_quote_chars -= len(line)
        if not quotes:
            continue
        sources.append({
            "id": f"S{len(sources) + 1}", "path": source["path"],
            "sha256": source["sha256"], "revision": source["revision"],
            "title": source["title"], "url": source["url"],
            "quotes": {f"Q{i + 1}": text for i, text in enumerate(quotes[:6])},
        })
        if len(sources) == MAX_SOURCES:
            break
    paths = {source["path"]: source["sha256"] for source in sources}
    recent = []
    for record in previous:
        report = record.get("review", {})
        manifest = {source["id"]: source for source in report.get("sources", [])}
        delivered_findings = {
            part.get("finding")
            for index, part in enumerate(record.get("parts", []))
            if index < len(record.get("message_ids", []))
        }
        for finding in report.get("findings", []):
            if finding["id"] not in delivered_findings and finding["id"] not in record.get("feedback", {}):
                continue
            cited = [manifest[item["source"]] for item in finding["evidence"]]
            if any(paths.get(source["path"]) != source["sha256"] for source in cited):
                continue
            recent.append({
                "signature": finding_signature(finding, manifest),
                "statement": finding["statement"][:350],
                "feedback": record.get("feedback", {}).get(finding["id"], {}),
            })
    return {
        "date": context["date"], "question": QUESTION, "sources": sources,
        "focus": [
            {"title": goal["title"], "text": goal["text"][:700]}
            for goal in context.get("goals", [])[:5]
        ],
        # Anchors only, never quotable evidence: the receipt cites notes, not tasks.
        "open_tasks": [
            {
                "title": task["title"][:120],
                "next_action": task["next_action"][:200] if isinstance(task.get("next_action"), str) else "",
            }
            for task in anchor_tasks(context.get("open_tasks", []))
        ][:8],
        "limitations": list(dict.fromkeys([
            "A bounded selection of non-sensitive mindVault excerpts, not the whole vault.",
            "Work vaults, the private mirror and generated reviews are excluded. Personal knowledge is not assessed.",
            *context.get("warnings", []),
        ]))[:8],
        "previous_findings": recent[-12:],
        "previous_decisions": [
            {"signature": item["signature"], "review_on": item["feedback"].get("review_on")}
            for item in recent
        ],
    }


def finding_signature(finding: dict[str, Any], manifest: dict[str, Any]) -> str:
    versions = sorted({
        (
            manifest[item["source"]]["path"], manifest[item["source"]]["sha256"],
            item["quote"].replace("\r\n", "\n").replace("\r", "\n"),
        )
        for item in finding["evidence"]
    })
    return fingerprint([finding["kind"], versions])


def review_schema(packet: dict[str, Any]) -> dict[str, Any]:
    """Candidate ideas; the model writes evidence first and rates value last."""
    evidence = [
        {
            "type": "object", "additionalProperties": False,
            "properties": {
                "source": {"type": "string", "enum": [source["id"]]},
                "quote_id": {"type": "string", "enum": list(source["quotes"])},
            },
            "required": ["source", "quote_id"],
        }
        for source in packet["sources"]
    ]
    idea = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "kind": {"type": "string", "enum": IDEA_KINDS},
            "evidence": {
                "type": "array", "minItems": 1, "maxItems": 3,
                "items": {"anyOf": evidence} if evidence else {"type": "null"},
            },
            "title": {"type": "string", "description": "A concrete headline of at most 8 words. Not a question."},
            "statement": {"type": "string", "description": "The idea in at most 2 sentences and 40 words."},
            "why": {"type": "string", "description": "Why it helps the owner now, at most 30 words. Name the goal or project."},
            "next_step": {"type": "string", "description": "One command that starts with a verb, at most 20 words, done in 30 minutes or less."},
            "action": {"type": "string", "enum": IDEA_ACTIONS},
            "basis": {"type": "string", "enum": ["observed", "inferred"]},
            "relationship": {"type": "string", "enum": ["none"]},
            "research_question": {
                "type": "string",
                "description": "One public web question about how others do this. No names, private facts or project names. Empty if not useful.",
            },
            "value": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        },
        "required": sorted(_FIELDS),
    }
    return {
        "type": "object", "additionalProperties": False,
        "properties": {"findings": {
            "type": "array", "maxItems": MAX_CANDIDATES if evidence else 0, "items": idea,
        }},
        "required": ["findings"],
    }


def _idea_text(value: object, limit: int) -> str:
    """An idea states an action; text about the review's own inputs is not one.

    memex rejects a whole review, and the dashboard hides it, for private words,
    secrets or control characters. So one candidate with them is left out instead.
    """
    text = safe_text(value, limit)
    if (
        "?" in text or _META.search(text) or _REVIEW_SENSITIVE_CONTENT.search(text)
        or _SENSITIVE_CONTENT.search(text) or _SECRET.search(text)
        or any(ord(char) < 32 and char not in "\n\t\r" for char in text)
    ):
        raise PlanError("invalid_text")
    return text


def _folded(text: str) -> list[str]:
    return [word.casefold() for word in _WORD.findall(text)]


def _runs(words: list[str]) -> set[tuple[str, ...]]:
    """Runs of COPIED_WORDS words with at most one common word; others copy nothing."""
    def uncommon(word: str) -> bool:
        return word not in _COMMON and not (word.isdigit() and len(word) <= 2)

    return {
        tuple(words[index:index + COPIED_WORDS])
        for index in range(len(words) - COPIED_WORDS + 1)
        if sum(map(uncommon, words[index:index + COPIED_WORDS])) >= COPIED_WORDS - 1
    }


def _names_and_numbers(text: str) -> tuple[set[str], set[str]]:
    """Probable names (2 or more capitalized words in a row) and numbers of 3 or more digits.

    Every part of a capitalized run counts, so "How Alex Example" still yields "alex example".
    Years count as numbers: "2000 EUR" is an amount, not a year.
    """
    names: set[str] = set()
    numbers: set[str] = set()
    run: list[str] = []
    for word in [*_WORD.findall(text), ""]:
        if word[:1].isupper():
            run.append(word.casefold())
            continue
        names.update(
            " ".join(run[start:end])
            for start in range(len(run)) for end in range(start + 2, len(run) + 1)
        )
        run = []
        if sum(char.isdigit() for char in word) >= 3:
            numbers.add(word.casefold())
    return names, numbers


def _texts(*values: object) -> list[str]:
    return [value for value in values if isinstance(value, str) and value.strip()]


def _corpus(texts: list[str]) -> str:
    return " " + " | ".join(" ".join(_folded(text)) for text in texts) + " "


def research_question(value: object, packet: dict[str, Any]) -> str:
    """The idea's web question if it is public, otherwise "".

    Web search can process the question outside the Azure compliance boundary. The card
    shows the question before the owner taps Tell me more, and only a question that the
    delivered card showed is searched. These checks first remove what is clearly private:
    - a private word (the rule for other model-written public questions) or a hidden
      control or format character;
    - 4 words in a row copied from the owner's tasks, goals, feedback, earlier ideas or notes;
    - a whole open task title of 3 or more words;
    - a number of 3 or more digits from the owner's tasks, goals, feedback or earlier ideas;
    - a name from those texts, unless the notes also use it: then it is a tool or topic.
    A shared topic word is fine. A one-word name looks like a tool name, so the owner
    decides on those when the card shows the question.
    """
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        text = public_knowledge_question(value.strip())
    except (KnowledgeError, PlanError):
        return ""
    # The checks below read words only; hidden characters could carry text past them.
    if any(unicodedata.category(char).startswith("C") for char in text):
        return ""
    tasks = [task for task in packet.get("open_tasks") or [] if isinstance(task, dict)]
    earlier = [item for item in packet.get("previous_findings") or [] if isinstance(item, dict)]
    # Earlier ideas were written from the owner's tasks and goals, so they count as the owner's text.
    personal = _texts(
        *(part for task in tasks for part in (task.get("title"), task.get("next_action"))),
        *(part for goal in packet.get("focus") or [] for part in (goal.get("title"), goal.get("text"))),
        *((item.get("feedback") or {}).get("text") for item in earlier),
        *(item.get("statement") for item in earlier),
    )
    notes = _texts(
        *(part for source in packet.get("sources") or []
          for part in (source.get("title"), *(source.get("quotes") or {}).values())),
    )
    words = _folded(text)
    joined = f" {' '.join(words)} "
    for task in tasks:
        title = _folded(task.get("title") or "")
        if len(title) >= 3 and f" {' '.join(title)} " in joined:
            return ""
    runs = _runs(words)
    if any(runs & _runs(_folded(item)) for item in personal + notes):
        return ""
    names, numbers = _names_and_numbers(text)
    personal_text, note_text = _corpus(personal), _corpus(notes)
    if any(f" {number} " in personal_text for number in numbers):
        return ""
    if any(f" {name} " in personal_text and f" {name} " not in note_text for name in names):
        return ""
    return text


def complete_review_with_cards(raw: object, packet: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Keep the single most valuable new idea; resolve quote IDs, never model-written quotes.

    Returns the publishable receipt v1 review and the private cards keyed by finding ID.
    """
    if not isinstance(raw, dict) or set(raw) != {"findings"}:
        raise EvolveError("invalid_review_shape")
    rows = raw["findings"]
    if not isinstance(rows, list) or len(rows) > MAX_CANDIDATES:
        raise EvolveError("review_capacity")
    sources = {source["id"]: source for source in packet["sources"]}
    review: dict[str, Any] = {
        "version": 1, "as_of": packet["date"],
        "scope": {
            "question": QUESTION, "coverage": "bounded",
            "personal_knowledge": "not_assessed", "limitations": list(packet["limitations"]),
        },
        "sources": [
            {key: source[key] for key in ("id", "path", "sha256")}
            for source in packet["sources"]
        ],
        "findings": [], "proposals": [],
    }
    candidates: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    signatures: set[str] = set()
    weak = 0
    for order, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != _FIELDS:
            raise EvolveError("invalid_finding_shape")
        if (
            row["kind"] not in IDEA_KINDS or row["basis"] not in ("observed", "inferred")
            or row["action"] not in IDEA_ACTIONS or row["relationship"] != "none"
            or type(row["value"]) is not int or not 1 <= row["value"] <= 5
            or not isinstance(row["research_question"], str)
            or not isinstance(row["evidence"], list) or not 1 <= len(row["evidence"]) <= 3
        ):
            raise EvolveError("invalid_finding")
        finding: dict[str, Any] = {"kind": row["kind"], "basis": row["basis"], "evidence": []}
        for item in row["evidence"]:
            if not isinstance(item, dict) or set(item) != {"source", "quote_id"}:
                raise EvolveError("invalid_evidence_reference")
            source = sources.get(item["source"]) if isinstance(item["source"], str) else None
            if source is None or not isinstance(item["quote_id"], str) or item["quote_id"] not in source["quotes"]:
                raise EvolveError("unavailable_evidence")
            finding["evidence"].append({
                "source": item["source"], "quote": source["quotes"][item["quote_id"]],
            })
        signature = finding_signature(finding, sources)
        previous = [
            item for item in packet["previous_decisions"] if item["signature"] == signature
        ]
        if previous:
            revisit = previous[-1]["review_on"]
            if not revisit or revisit > packet["date"]:
                continue
        if signature in signatures:
            continue
        if row["value"] < MIN_IDEA_VALUE:
            weak += 1
            continue
        try:
            card = {
                "title": _idea_text(row["title"], MAX_TITLE).rstrip(" .!"),
                "idea": _idea_text(row["statement"], MAX_IDEA),
                "why": _idea_text(row["why"], MAX_WHY),
                "step": _idea_text(_STEP_PREFIX.sub("", row["next_step"]), MAX_STEP),
            }
            statement = _idea_text(f"{card['title']}. {card['idea']}\nWhy it helps: {card['why']}", 700)
        except PlanError:
            weak += 1
            continue
        # Only an accepted idea makes a later one with the same quotes a repeat.
        signatures.add(signature)
        card["research_question"] = research_question(row["research_question"], packet)
        card["value"] = row["value"]
        finding["action"] = row["action"]
        finding["statement"] = statement
        candidates.append((-row["value"], order, finding, card))
    cards: dict[str, Any] = {}
    if candidates:
        _, _, chosen, card = min(candidates, key=lambda candidate: candidate[:2])
        step = card.pop("step")
        review["findings"].append({
            "id": "F1", "kind": chosen["kind"], "basis": chosen["basis"],
            "statement": chosen["statement"], "evidence": chosen["evidence"],
        })
        review["proposals"].append({
            "id": "P1", "finding": "F1", "action": chosen["action"],
            "status": "proposed", "next_step": step,
        })
        cards["F1"] = card
    if weak:
        review["scope"]["limitations"].append(WEAK_IDEAS_NOTE)
    return deepcopy(review), deepcopy(cards)


def complete_review(raw: object, packet: dict[str, Any]) -> dict[str, Any]:
    return complete_review_with_cards(raw, packet)[0]


def idea_keyboard(date_key: str, finding_id: str) -> list[list[dict[str, str]]]:
    return [
        [{"text": "\U0001f50e Tell me more", "callback_data": f"evolve1|more|{date_key}|{finding_id}"}],
        [
            {"text": "Already know", "callback_data": f"evolve1|known|{date_key}|{finding_id}"},
            {"text": "Not useful", "callback_data": f"evolve1|dismiss|{date_key}|{finding_id}"},
        ],
    ]


def _shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def note_links(finding: dict[str, Any], sources: dict[str, Any]) -> list[str]:
    """Named links to the owner's notes, never raw URLs."""
    links: list[str] = []
    seen: set[str] = set()
    for item in finding["evidence"]:
        source = sources.get(item["source"])
        if not source or source.get("url") in seen:
            continue
        seen.add(source.get("url"))
        label = _shorten(source.get("title") or "Note", 48)
        links.append(github_link(source.get("url"), label) or escape(label))
    return links


def web_question_line(question: str) -> str:
    """The card line that shows the owner the exact web question before the tap."""
    return f"<i>Tell me more searches the web for \u201c{escape(question)}\u201d.</i>"


def idea_card(
    finding: dict[str, Any], proposal: dict[str, Any], card: dict[str, Any] | None,
    sources: dict[str, Any], *, web_search: bool = False,
) -> str:
    title = card["title"] if card else LEGACY_TITLES.get(finding["kind"], "Idea")
    lines = [f"\U0001f4a1 <b>{escape(title)}</b>", "", escape(card["idea"] if card else finding["statement"])]
    if card:
        lines += ["", f"<b>Why it helps you:</b> {escape(card['why'])}"]
    lines += ["", f"<b>First step:</b> {escape(proposal['next_step'])}"]
    links = note_links(finding, sources)
    footer = ["<i>From your notes:</i> " + " \u00b7 ".join(links)] if links else []
    question = (card or {}).get("research_question") if web_search else ""
    if question:
        # Shown before the tap, so the owner sees exactly what would leave mindMe.
        footer.append(web_question_line(question))
    if footer:
        lines += ["", *footer]
    return "\n".join(lines)


def telegram_parts(
    review: dict[str, Any], receipt: dict[str, Any], packet: dict[str, Any],
    cards: dict[str, Any] | None = None, *, web_search: bool = False,
) -> list[dict[str, Any]]:
    """One HTML card for each idea. A quiet day sends nothing.

    The publication receipt is shown by /evolve. It is not announced every morning.
    """
    sources = {source["id"]: source for source in packet["sources"]}
    proposals = {proposal["finding"]: proposal for proposal in review["proposals"]}
    parts: list[dict[str, Any]] = []
    for finding in review["findings"]:
        text = idea_card(
            finding, proposals[finding["id"]], (cards or {}).get(finding["id"]), sources, web_search=web_search,
        )
        if units(text) > 3900:
            raise EvolveError("telegram_review_capacity")
        parts.append({
            "text": text, "finding": finding["id"], "format": "HTML",
            "keyboard": idea_keyboard(review["as_of"], finding["id"]),
        })
    return parts


