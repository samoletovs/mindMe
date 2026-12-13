"""Source-bound proposals and deterministic presentation for action briefings."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import date, timedelta
from typing import Any

from telegram_format import (
    TelegramHTMLReply, escape, excerpt, github_link, html_reply, inline_text, units, word_count,
)

MAX_TEXT = 700
MAX_PROPOSALS = 1
MAX_MODEL_SOURCES = 24
MAX_MODEL_CHANGES = 2
MAX_MODEL_GOALS = 5
MAX_FOCUS_TEXT = 500
MAX_REASON_TEXT = 500
PROPOSAL_ACTIONS = {
    "research": (
        "Research", "Start research",
        "One public question, at most 5 sources, one short report. No further jobs. "
        "Uses the current research service.",
    ),
    "create_task": (
        "Draft task", "Draft task",
        "Prepare one draft task for review. Approval does not instantly publish "
        "the task or complete any work.",
    ),
    "review_task": (
        "Next step", "Select next step",
        "Select this next action only. The existing task stays open. Approval "
        "does not complete it.",
    ),
    "update_task": (
        "Edit task", "Approve edit",
        "Prepare one edit for review. Only the next-action field changes when "
        "that edit is applied. The task is not completed.",
    ),
}
RETRYABLE_PLAN_ERRORS = frozenset({
    "invalid_text", "invalid_model_plan", "invalid_plan", "unbacked_focus",
    "invalid_changes", "invalid_change", "unbacked_change", "invalid_proposal",
    "unsupported_action", "unbacked_proposal", "not_a_task",
    "task_creation_requires_idea", "research_requires_knowledge_source",
    "task_requires_single_line",
})
_PLAN_ERROR_CODES = RETRYABLE_PLAN_ERRORS | {
    "unsafe_text", "research_requires_non_sensitive_question",
    "briefing_model_not_configured", "briefing_context_limit",
    "briefing_model_refused",
}
_SECRET = re.compile(
    r"(?i)(?:\b(?:password|api[_ -]?key|token|secret)\s*[:=]\s*\S+|"
    r"\bBearer\s+\S+|https?://\S+[?&](?:code|key|token)=\S+|"
    r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b)"
)
_PRIVATE_RESEARCH = re.compile(
    r"(?i)(?:\b(?:salary|paycheck|balance|account number|medical|diagnosis|"
    r"passport|government id|legal case|tax return|compensation)\b|"
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b\d{12,}\b)"
)


class PlanError(ValueError):
    """An invalid plan; messages must never contain source content."""

    @property
    def code(self) -> str:
        value = self.args[0] if len(self.args) == 1 else None
        return value if isinstance(value, str) and value in _PLAN_ERROR_CODES else "unclassified_plan_error"


def safe_text(value: object, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise PlanError("invalid_text")
    if _SECRET.search(value):
        raise PlanError("unsafe_text")
    return value.strip()


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()


def public_research_question(value: object) -> str:
    text = safe_text(value)
    if _PRIVATE_RESEARCH.search(text):
        raise PlanError("research_requires_non_sensitive_question")
    return text


def task_due(task: dict[str, Any], today: date) -> bool:
    for key, horizon in (("deadline", today + timedelta(days=7)), ("review_on", today)):
        value = task.get(key)
        if value and date.fromisoformat(value) <= horizon:
            return True
    return task.get("focus_on") == today.isoformat()


def due_tasks(context: dict[str, Any], today: date) -> list[dict[str, Any]]:
    """Hard deadlines first; an old waiting review must not displace one."""
    def priority(task: dict[str, Any]) -> tuple[int, str, str]:
        deadline = task.get("deadline")
        if deadline and date.fromisoformat(deadline) <= today + timedelta(days=7):
            return 0, deadline, task.get("path", "")
        if task.get("focus_on") == today.isoformat():
            return 1, today.isoformat(), task.get("path", "")
        return 3 if task.get("waiting_for") else 2, task.get("review_on", ""), task.get("path", "")

    return sorted(
        [task for task in context.get("tasks", []) if task_due(task, today)],
        key=priority,
    )


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def _day_label(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


def task_timing(task: dict[str, Any], today: date) -> str:
    """Plain timing words, no abbreviations such as '5d' (ASD-STE100)."""
    parts = []
    if task.get("deadline"):
        day = date.fromisoformat(task["deadline"])
        delta = (day - today).days
        parts.append(
            "Due today" if delta == 0 else "Due tomorrow" if delta == 1
            else f"Due {_day_label(day)}, in {_days(delta)}" if delta > 1
            else f"Was due {_day_label(day)}, {_days(-delta)} ago"
        )
    if task.get("review_on"):
        day = date.fromisoformat(task["review_on"])
        delta = (day - today).days
        parts.append(
            "Review today" if delta == 0 else f"Review on {_day_label(day)}" if delta > 0
            else f"Review was due {_days(-delta)} ago"
        )
    if task.get("focus_on") == today.isoformat():
        parts.append("Chosen for today")
    if task.get("waiting_for"):
        parts.append("Waiting: " + task["waiting_for"])
    return " · ".join(parts)


def source_map(context: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sources = {
        source["path"]: source
        for source in context.get("sources", [])
        if isinstance(source.get("path"), str)
    }
    for task in context.get("tasks", []):
        if not task.get("path") or not task.get("revision"):
            continue
        sources[task["path"]] = {
            **task,
            "kind": "task",
            "digest": fingerprint(
                {key: task.get(key) for key in (
                    "title", "next_action", "review_on", "deadline", "waiting_for",
                )}
            ),
        }
    return sources


def _select_model_sources(
    context: dict[str, Any], sources: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reserve change/goal evidence before task-first filling; due tasks render separately."""
    changes = [
        sources[item["path"]] for item in context.get("changes", [])
        if item.get("path") in sources
    ][:MAX_MODEL_CHANGES]
    goals = [item for item in sources.values() if item["kind"] == "goal"][:MAX_MODEL_GOALS]
    remaining = sorted(
        sources.values(), key=lambda item: (item["kind"] != "task", item["kind"] != "goal"),
    )
    selected: dict[str, dict[str, Any]] = {}
    for item in [*changes, *goals, *remaining]:
        selected.setdefault(item["path"], item)
        if len(selected) == MAX_MODEL_SOURCES:
            break
    return list(selected.values())


def model_input(context: dict[str, Any], memories: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep operational permissions out of model-controlled data."""
    sources = source_map(context)
    selected = _select_model_sources(context, sources)
    selected_paths = {item["path"] for item in selected}
    changes = [
        item for item in context.get("changes", [])
        if item.get("path") in selected_paths
    ]
    deferred = len(sources) - len(selected)
    warnings = list(context.get("warnings", []))
    if deferred:
        warnings.append(
            f"{deferred} source records were not included in the model evidence packet. "
            "Due tasks are still listed independently."
        )
    return {
        "date": context["date"],
        "initial_baseline": context.get("initial_baseline", False),
        "goals": [
            {key: item.get(key, "")[:700] for key in ("path", "title", "text")}
            for item in context.get("goals", [])[:MAX_MODEL_GOALS]
        ],
        "sources": [
            {key: (item.get(key, "")[:700] if isinstance(item.get(key), str) else item.get(key)) for key in (
                "path", "kind", "title", "text", "next_action", "review_on",
                "deadline", "waiting_for",
            )}
            for item in selected
        ],
        "changed_paths": [item["path"] for item in changes],
        "change_kinds": {item["path"]: item.get("change_kind", "newly_available") for item in changes},
        "deferred_source_count": deferred,
        "corrections": [
            {"source_path": item["source_path"], "text": item["text"]}
            for item in memories[:12] if item.get("active", True)
        ],
        "warnings": warnings,
        "decisions": context.get("decisions", [])[:40],
        "personal_signals": (context.get("extras") or {}).get("signals", []),
    }


PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "focus": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object", "additionalProperties": False,
                    "properties": {
                        "path": {"type": "string"},
                        "text": {"type": "string", "description": f"Nonempty focus, at most {MAX_FOCUS_TEXT} characters."},
                    },
                    "required": ["path", "text"],
                },
            ],
        },
        "changes": {
            "type": "array", "maxItems": 2,
            "items": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "path": {"type": "string"},
                    "why": {"type": "string", "description": f"Nonempty reason, at most {MAX_REASON_TEXT} characters."},
                },
                "required": ["path", "why"],
            },
        },
        "proposal": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object", "additionalProperties": False,
                    "properties": {
                        "kind": {"type": "string", "enum": ["review_task", "create_task", "research"]},
                        "source_path": {"type": "string"},
                        "text": {"type": "string", "description": f"Nonempty proposal, at most {MAX_TEXT} characters; create_task must be one line."},
                        "why": {"type": "string", "description": f"Nonempty reason, at most {MAX_REASON_TEXT} characters."},
                    },
                    "required": ["kind", "source_path", "text", "why"],
                },
            ],
        },
    },
    "required": ["focus", "changes", "proposal"],
}

def plan_schema(context: dict[str, Any]) -> dict[str, Any]:
    """Constrain the model to evidence it was actually given, including empty deltas."""
    schema = deepcopy(PLAN_SCHEMA)
    sources = {
        item["path"]: item.get("kind")
        for item in context.get("sources", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    focus = schema["properties"]["focus"]
    if sources:
        focus["anyOf"][1]["properties"]["path"]["enum"] = sorted(sources)
    else:
        schema["properties"]["focus"] = {"type": "null"}
    changed = sorted(set(context.get("changed_paths", [])) & sources.keys())
    changes = schema["properties"]["changes"]
    if changed:
        changes["items"]["properties"]["path"]["enum"] = changed
    else:
        changes["maxItems"] = 0
    template = schema["properties"]["proposal"]["anyOf"][1]
    proposals: list[dict[str, Any]] = [{"type": "null"}]
    for kind, allowed in (
        ("review_task", {"task"}),
        ("create_task", {"idea"}),
        ("research", {"idea", "note", "research", "wiki"}),
    ):
        paths = sorted(path for path, source_kind in sources.items() if source_kind in allowed)
        if not paths:
            continue
        proposal = deepcopy(template)
        proposal["properties"]["kind"]["enum"] = [kind]
        proposal["properties"]["source_path"]["enum"] = paths
        proposals.append(proposal)
    schema["properties"]["proposal"] = (
        {"anyOf": proposals} if len(proposals) > 1 else {"type": "null"}
    )
    return schema


def validate_plan(
    raw: dict[str, Any], context: dict[str, Any], today: date,
    *, evidence_paths: set[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != {"focus", "changes", "proposal"}:
        raise PlanError("invalid_plan")
    sources = source_map(context)
    if evidence_paths is None:
        evidence_paths = {item["path"] for item in _select_model_sources(context, sources)}
    sources = {path: item for path, item in sources.items() if path in evidence_paths}
    focus = raw["focus"]
    if focus is None:
        focus = "Nothing is due from you today. Choose one main task for today."
    elif (
        not isinstance(focus, dict) or set(focus) != {"path", "text"}
        or not isinstance(focus["path"], str) or focus["path"] not in sources
    ):
        raise PlanError("unbacked_focus")
    else:
        focus = safe_text(focus["text"], MAX_FOCUS_TEXT) + "\nSource: " + (
            sources[focus["path"]].get("url") or focus["path"]
        )
    changes = raw["changes"]
    if not isinstance(changes, list) or len(changes) > 2:
        raise PlanError("invalid_changes")
    changed = {source["path"] for source in context.get("changes", [])}
    change_kinds = {source["path"]: source.get("change_kind") for source in context.get("changes", [])}
    normalized = []
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"path", "why"}:
            raise PlanError("invalid_change")
        if not isinstance(change["path"], str) or change["path"] not in changed or change["path"] not in sources:
            raise PlanError("unbacked_change")
        normalized.append({
            "source": {**sources[change["path"]], "change_kind": change_kinds[change["path"]]},
            "why": safe_text(change["why"], MAX_REASON_TEXT),
        })
    proposal = raw["proposal"]
    if proposal is not None:
        if not isinstance(proposal, dict) or set(proposal) != {"kind", "source_path", "text", "why"}:
            raise PlanError("invalid_proposal")
        kind = proposal["kind"]
        if not isinstance(kind, str) or kind not in {"review_task", "create_task", "research"}:
            raise PlanError("unsupported_action")
        if not isinstance(proposal["source_path"], str):
            raise PlanError("unbacked_proposal")
        source = sources.get(proposal["source_path"])
        if source is None or not source.get("revision") or not source.get("digest"):
            raise PlanError("unbacked_proposal")
        if kind == "review_task" and source["kind"] != "task":
            raise PlanError("not_a_task")
        if kind == "create_task" and source["kind"] != "idea":
            raise PlanError("task_creation_requires_idea")
        if kind == "research" and source["kind"] not in {"idea", "note", "research", "wiki"}:
            raise PlanError("research_requires_knowledge_source")
        text = public_research_question(proposal["text"]) if kind == "research" else safe_text(proposal["text"])
        if kind == "create_task" and any(ord(char) < 32 for char in text):
            raise PlanError("task_requires_single_line")
        why = safe_text(proposal["why"], MAX_REASON_TEXT)
        action = {"kind": kind, "text": text}
        if kind == "review_task":
            action["path"] = source["path"]
        identity = fingerprint([source["path"], source["revision"], source["digest"], action, today.isoformat()])[:24]
        proposal = {
            "id": identity,
            "kind": kind,
            "text": text,
            "why": why,
            "source_path": source["path"],
            "source_revision": source["revision"],
            "source_digest": source["digest"],
            "source_url": source.get("url", ""),
            "status": "pending",
            "created_on": today.isoformat(),
            "expires_on": (today + timedelta(days=14)).isoformat(),
            "action": action,
            "message_ids": [],
        }
    return {
        "focus": focus, "focus_path": (raw.get("focus") or {}).get("path"),
        "changes": normalized, "proposal": proposal,
    }


def proposal_allowed(proposal: dict[str, Any], state: dict[str, Any], today: date) -> bool:
    for previous in state["proposals"].values():
        if (
            previous.get("source_path") != proposal["source_path"]
            or previous.get("source_digest") != proposal["source_digest"]
        ):
            continue
        status = previous.get("status")
        if status == "snoozed":
            if date.fromisoformat(previous["review_on"]) > today:
                return False
        elif status not in {"expired", "invalidated", "failed"}:
            return False
    return True


def markets_block(note: str) -> str:
    """The morning overview's markets block: a fixed heading and the escaped deterministic note."""
    return "<b>Markets</b>\n" + escape(note)


def render_briefing(
    plan: dict[str, Any], context: dict[str, Any], today: date,
) -> tuple[str, list[str]]:
    """One small overview, never a silent truncation of the underlying task list.

    Since 2026-12-13 the message leads with the date and weather, then one focus
    with its next step. Routine source notices and approval explanations live in
    /briefing details and on the proposal card, not in every morning message.
    """
    extras = context.get("extras") or {}
    header = f"\u2600\ufe0f <b>{today:%A} {today.day} {today:%B}</b>"
    weather = escape(str(extras["weather"])) if extras.get("weather") else ""
    lines = [header + (f"\n{weather}" if weather and units(weather) <= 180 else "")]
    footer = "<i>All tasks and notices: /briefing details</i>"
    delivered_paths: list[str] = []
    if (context.get("open_loops") or {}).get("status") not in {None, "available"}:
        # Without the task list, a short message could look like a quiet day.
        lines.append("\u26a0\ufe0f I could not load your tasks today. Tasks that are due can be missing here.")
    task = plan.get("focus_task")
    if task:
        title, _ = excerpt(task["title"], 140)
        if word_count(title) > 14:
            title = "Chosen task (full title: /briefing details)"
        action = inline_text(task.get("next_action") or "Open the task and choose its next step.")
        if units(action) > 650 or word_count(action) > 40:
            action = "Open the task and do its next step. Full wording: /briefing details."
        timing, _ = excerpt(task_timing(task, today), 230)
        if word_count(timing) > 20:
            timing = escape(task_timing({**task, "waiting_for": ""}, today)) + ". Waiting details: /briefing details"
        source = github_link(task.get("url"), "Open task")
        meta = " \u00b7 ".join(part for part in (f"<i>{timing}</i>" if timing else "", source) if part)
        lines.append(f"\U0001f3af <b>Focus: {title}</b>\n{action}" + (f"\n{meta}" if meta else ""))
    else:
        focus, separator, url = plan["focus"].rpartition("\nSource: ")
        if not separator:
            focus, url = plan["focus"], ""
        body = inline_text(focus)
        if units(body) > 750 or word_count(body) > 60:
            body = "Read the source before you choose a focus. The full suggestion does not fit here."
        source = github_link(url, "Read source")
        lines.append(f"\U0001f3af <b>Focus</b>\n{body}" + (f"\n{source}" if source else ""))

    def add(block: str) -> bool:
        candidate = "\n\n".join([*lines, block, footer])
        if units(candidate) > 3200 or word_count(candidate) > 190:
            return False
        lines.append(block)
        return True

    results = context.get("results", [])
    if results:
        link = github_link(results[0].get("url"), "View result")
        noun = "result" if len(results) == 1 else "results"
        if not add(
            f"\u2705 <b>Finished</b>\nI checked {len(results)} approved {noun}."
            + (f" {link}." if link else "") + " /proposals all"
        ):
            raise PlanError("morning_summary_too_long")
    if extras.get("markets"):
        # A reached market rule follows the required blocks and comes before the optional ones.
        add(markets_block(str(extras["markets"])))
    due = [item for item in due_tasks(context, today) if item.get("path") != plan.get("focus_path")]
    if due:
        rows = ["\U0001f4c5 <b>Also due</b>"]
        for item in due[:3]:
            title, _ = excerpt(item["title"], 85)
            timing, _ = excerpt(task_timing(item, today), 160)
            rows.append(f"\u2022 {title}" + (f" \u2014 <i>{timing}</i>" if timing else ""))
        if len(due) > 3:
            rows.append(f"{len(due) - 3} more tasks with dates: /briefing details")
        if not add("\n".join(rows)):
            add(f"\U0001f4c5 {len(due)} other tasks with dates: /briefing details")
    notes = []
    for change in plan["changes"]:
        source = change["source"]
        if source["path"] == plan.get("focus_path"):
            continue
        reason = inline_text(change["why"])
        # Keep the whole reason or defer it; a clipped qualification can reverse its meaning.
        if units(reason) > 280:
            continue
        title = " ".join(str(source["title"]).split())
        label = title if len(title) <= 90 else title[:89].rstrip() + "\u2026"
        notes.append((source["path"], f"\u2022 {github_link(source.get('url'), label) or escape(label)}: {reason}"))
    while notes:
        if add("\U0001f4dd <b>In your notes</b>\n" + "\n".join(row for _, row in notes)):
            delivered_paths.extend(path for path, _ in notes)
            break
        notes.pop()
    lines.append(footer)
    text = "\n\n".join(lines)
    if units(text) > 3200 or word_count(text) > 190:
        raise PlanError("morning_summary_too_long")
    return text, delivered_paths


def render_briefing_details(context: dict[str, Any], today: date) -> str:
    lines = [
        f"Morning details - {today.isoformat()}",
        "These are the current notes, not a repeat of this morning's message. No work is started.",
        "", "Tasks with dates to check",
    ]
    tasks = due_tasks(context, today)
    if not tasks:
        lines.append("No tasks with dates to check in the available records. Some sources may be missing. See below.")
    for task in tasks:
        lines.extend([
            "", task["title"], task_timing(task, today),
            "Next action: " + (task.get("next_action") or "Review the source task."),
            task.get("url") or task.get("path", ""),
        ])
    lines.extend(["", "Source notices", *(context.get("warnings") or ["No source limitations reported."])])
    extras = context.get("extras") or {}
    if extras.get("signals"):
        lines.extend(["", "Personal context (current snapshot)", *extras["signals"]])
    if extras.get("weather"):
        lines.extend(["", str(extras["weather"])])
    if not context.get("goals"):
        lines.extend(["", "No confirmed goals were available in the saved notes."])
    lines.extend(["", "Source updates (not necessarily new work)"])
    for source in context.get("changes", []):
        lines.extend([source["title"], source.get("url") or source["path"]])
    return "\n".join(lines)


def render_proposal(proposal: dict[str, Any]) -> TelegramHTMLReply:
    kind = proposal.get("kind")
    if not isinstance(kind, str) or kind not in PROPOSAL_ACTIONS:
        raise PlanError("unsupported_action")
    title, _, scope = PROPOSAL_ACTIONS[kind]
    action = escape(safe_text(proposal.get("text")))
    why = escape(safe_text(proposal.get("why"), MAX_REASON_TEXT))
    link = github_link(proposal.get("source_url"), "Open source") or "Source link unavailable."
    guidance = (
        "Use the original proposal's buttons, or reply to that message with "
        "<code>approve</code>, <code>decline</code>, <code>change: your correction</code>, "
        "<code>correction: context to remember</code>, or <code>snooze YYYY-MM-DD</code>."
    )
    if kind in {"review_task", "update_task"}:
        guidance += " When finished, reply <code>done</code> to the original proposal."
    return html_reply([
        f"<b>{title} - Why this?</b>",
        f"<b>Proposed action</b>\n{action}",
        f"<b>Why now</b>\n{why}",
        f"<b>What approval means</b>\n{scope}\nNo work starts before approval.",
        link,
        guidance,
    ])
