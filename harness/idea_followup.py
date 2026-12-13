"""Owner-requested follow-up for one daily idea: a researched brief, then a GitHub issue.

Tell me more researches only the idea's public question on the web, then writes a short
private brief from the idea, its note quotes and that research. Create GitHub issue opens
one issue that the owner can continue on a laptop. A repeated tap, a webhook retry or an
uncertain write never pays for a second brief or creates a second issue: a brief is saved
before it is sent, and a brief whose delivery is uncertain is sent again from that text.
State lives in the delivery record of the idea's day, so it expires with that record.
"""

from __future__ import annotations

import copy
import html
import logging
import re
import secrets
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from briefing_plan import PlanError, safe_text
from briefing_sources import _SENSITIVE_CONTENT
from briefing_state import BriefingStore
from evolve_feedback import ReviewFeedback
from execution_budget import execution_budget
from telegram_format import escape, units
from vault_evolve import LEGACY_TITLES, EvolveError, note_links, research_question, web_question_line

log = logging.getLogger("mindMe.harness")

# Paid attempts (web search and a model call) per day, failed ones included.
MAX_BRIEFS_PER_DAY = 5
LEASE_SECONDS = 300
# Time kept back from the paid work, so a failure can still release its claim.
RELEASE_RESERVE_SECONDS = 15
MAX_CITATIONS = 6
MAX_RESEARCH_CHARS = 6000
ISSUE_LABEL = "idea"
EFFORTS = ["about 30 minutes", "1 to 2 hours", "half a day", "several days"]
WANTED_DETAILS = "Wanted more details"
MADE_ISSUE = "Made a GitHub issue"
NOT_USEFUL_AFTER_DETAILS = "Not useful after the details"
_TRACKING = re.compile(r"(?i)^(?:utm_[a-z_]+|ref|ref_src|fbclid|gclid|mc_[a-z]+)$")
_SECRET_QUERY = re.compile(
    r"(?i)^(?:code|key|token|sig|signature|secret|password|auth|session|api_key|access_token)$"
)


class FollowUpError(RuntimeError):
    """A content-free follow-up failure code."""


def clean_url(value: object) -> str | None:
    """A public https link without tracking or credential-like parameters, or None."""
    if not isinstance(value, str) or len(value) > 600:
        return None
    try:
        parts = urlsplit(value.strip())
        query = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if any(_SECRET_QUERY.match(name) for name, _ in query):
        return None
    url = urlunsplit((
        "https", parts.netloc, parts.path or "/",
        urlencode([(name, item) for name, item in query if not _TRACKING.match(name)]), "",
    ))
    if len(url) > 400 or any(char.isspace() or ord(char) < 32 or char in '<>"\\' for char in url):
        return None
    return url


def clean_citations(raw: object) -> list[dict[str, str]]:
    """Unique, safe web sources in first-cited order."""
    citations: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        url = clean_url(item.get("url")) if isinstance(item, dict) else None
        if not url or any(existing["url"] == url for existing in citations):
            continue
        domain = (urlsplit(url).hostname or "").removeprefix("www.")
        title = item.get("title") if isinstance(item.get("title"), str) else ""
        title = " ".join(title.split())[:120] or domain
        citations.append({"url": url, "title": title, "domain": domain})
        if len(citations) == MAX_CITATIONS:
            break
    return citations


def brief_schema(citation_count: int) -> dict[str, Any]:
    return {
        "type": "object", "additionalProperties": False,
        "properties": {
            "what": {"type": "string", "description": "What the method or thing is, in 2 or 3 sentences and at most 60 words."},
            "practices": {
                "type": "array", "minItems": 1, "maxItems": 4,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {
                        "text": {"type": "string", "description": "One way other people do this, at most 30 words."},
                        "source": {"type": "integer", "enum": list(range(citation_count + 1))},
                    },
                    "required": ["text", "source"],
                },
            },
            "plan": {
                "type": "array", "minItems": 2, "maxItems": 4,
                "items": {"type": "string", "description": "One step for the owner as a command, at most 20 words."},
            },
            "watch_out": {"type": "string", "description": "The main risk or limit, at most 35 words."},
            "effort": {"type": "string", "enum": EFFORTS},
        },
        "required": ["what", "practices", "plan", "watch_out", "effort"],
    }


def _brief_text(value: object, limit: int) -> str:
    text = safe_text(value, limit)
    if _SENSITIVE_CONTENT.search(text):
        raise PlanError("unsafe_text")
    return text


def validate_brief(raw: object, citation_count: int) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != {"what", "practices", "plan", "watch_out", "effort"}:
        raise FollowUpError("invalid_brief_shape")
    try:
        practices = []
        for item in raw["practices"] if isinstance(raw["practices"], list) else []:
            if (
                not isinstance(item, dict) or set(item) != {"text", "source"}
                or type(item["source"]) is not int or not 0 <= item["source"] <= citation_count
            ):
                raise FollowUpError("invalid_brief_practice")
            practices.append({"text": _brief_text(item["text"], 300), "source": item["source"]})
        plan = [_brief_text(step, 200) for step in raw["plan"]] if isinstance(raw["plan"], list) else []
        if not 1 <= len(practices) <= 4 or not 2 <= len(plan) <= 4 or raw["effort"] not in EFFORTS:
            raise FollowUpError("invalid_brief")
        return {
            "what": _brief_text(raw["what"], 500), "practices": practices, "plan": plan,
            "watch_out": _brief_text(raw["watch_out"], 300), "effort": raw["effort"],
        }
    except PlanError:
        raise FollowUpError("invalid_brief_text") from None


def _web_link(citation: dict[str, str], label: str) -> str:
    return f'<a href="{html.escape(citation["url"], quote=True)}">{escape(label)}</a>'


def _cited(citations: list[dict[str, str]], practice: dict[str, Any]) -> dict[str, str] | None:
    """The web source behind a practice; 0 or an unknown number means general knowledge."""
    number = practice["source"]
    return citations[number - 1] if 0 < number <= len(citations) else None


def render_brief(
    title: str, brief: dict[str, Any], citations: list[dict[str, str]], notes: list[str], *,
    web: bool, question: str = "",
) -> str:
    lines = [f"\U0001f50e <b>{escape(title)}</b>", "", escape(brief["what"]), "", "<b>How others do it</b>"]
    for practice in brief["practices"]:
        source = _cited(citations, practice)
        lines.append("\u2022 " + escape(practice["text"]) + (f" ({_web_link(source, source['domain'])})" if source else ""))
    lines += ["", "<b>Plan for you</b>"]
    lines += [f"{number}. {escape(step)}" for number, step in enumerate(brief["plan"], 1)]
    lines += [f"<i>Effort: {escape(brief['effort'])}.</i>", "", f"<b>Watch out:</b> {escape(brief['watch_out'])}"]
    if notes:
        lines += ["", "<i>From your notes:</i> " + " \u00b7 ".join(notes)]
    lines.append(
        # The exact text that went to the web, so the owner can see what left mindMe.
        f"<i>I searched the web for \u201c{escape(question)}\u201d. Check the linked facts before you act.</i>"
        if web and question else
        "<i>I searched the web for this. Check the linked facts before you act.</i>" if web
        else "<i>I did not search the web for this. Check the facts before you act.</i>"
    )
    text = "\n".join(lines)
    if units(text) > 3900:
        raise FollowUpError("brief_too_long")
    return text


def brief_keyboard(date_key: str, finding_id: str) -> list[list[dict[str, str]]]:
    return [
        [{"text": "\U0001f4cc Create GitHub issue", "callback_data": f"evolve1|issue|{date_key}|{finding_id}"}],
        [{"text": "Not useful", "callback_data": f"evolve1|skip|{date_key}|{finding_id}"}],
    ]


def issue_button(issue: dict[str, Any]) -> list[list[dict[str, str]]]:
    return [[{"text": f"\U0001f4cc Open issue #{issue['number']}", "url": issue["url"]}]]


def _md(text: str) -> str:
    """Plain text that cannot open a Markdown link, image or HTML element in the issue."""
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", " ".join(text.split()))


def issue_body(
    idea: dict[str, str], brief: dict[str, Any], citations: list[dict[str, str]],
    notes: list[dict[str, str]], *, date_key: str, marker: str, web: bool, question: str = "",
) -> str:
    lines = [
        f"<!-- {marker} -->",
        "## Idea", "", _md(idea["idea"]), "",
        f"**Why it helps:** {_md(idea['why'])}" if idea.get("why") else "",
        f"**First step:** {_md(idea['step'])}", "",
        "## What it is", "", _md(brief["what"]), "",
        "## How others do it", "",
    ]
    for practice in brief["practices"]:
        source = _cited(citations, practice)
        lines.append(f"- {_md(practice['text'])}" + (f" ([{_md(source['domain'])}](<{source['url']}>))" if source else ""))
    lines += ["", "## Plan", ""]
    lines += [f"{number}. {_md(step)}" for number, step in enumerate(brief["plan"], 1)]
    lines += ["", f"Effort: {brief['effort']}.", "", "## Watch out", "", _md(brief["watch_out"]), "", "## Sources", ""]
    # Angle brackets keep a parenthesis in a URL from ending the Markdown link.
    lines += [f"- Note: [{_md(note['title'])}](<{note['url']}>)" for note in notes]
    if web and question:
        lines.append(f"- Web search: {_md(question)}")
    lines += [f"- Web: [{_md(citation['title'])}](<{citation['url']}>)" for citation in citations]
    lines += [
        "", "## Next", "",
        "- [ ] Read the sources and check the facts",
        "- [ ] Do the first step",
        "- [ ] Decide: build it, park it or drop it",
        "- [ ] Close this issue with the result",
        "",
        f"_Created by mindMe from the daily idea of {date_key}, after you asked for it. "
        + ("Facts from the web are not checked._" if web else "The web was not searched._"),
    ]
    return "\n".join(lines)


class IdeaFollowUp(ReviewFeedback):
    """Tell me more and Create GitHub issue for one delivered idea."""

    def __init__(
        self, *, store: BriefingStore, revision: Callable[[str], str | None],
        brief: Callable[[dict[str, Any]], dict[str, Any]],
        send_html: Callable[[str, list[list[dict[str, str]]] | None], int],
        create_issue: Callable[[str, str], dict[str, Any]],
        find_issue: Callable[[str], dict[str, Any] | None],
        research: Callable[[str], dict[str, Any] | None] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        super().__init__(store=store, revision=revision, clock=clock)
        self.research, self.brief, self.send_html = research, brief, send_html
        self.create_issue, self.find_issue = create_issue, find_issue

    def status(self, key: str, finding_id: str) -> dict[str, Any]:
        """A cheap peek that chooses the button acknowledgement; claims still decide."""
        record = self.store.read()["deliveries"].get(key) or {}
        return copy.deepcopy((record.get("follow_ups") or {}).get(finding_id) or {})

    @staticmethod
    def _idea(record: dict[str, Any], finding_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        finding = next((item for item in record["review"]["findings"] if item["id"] == finding_id), None)
        proposal = next((item for item in record["review"]["proposals"] if item["finding"] == finding_id), None)
        if finding is None or proposal is None:
            raise EvolveError("invalid_finding_identifier")
        card = (record.get("cards") or {}).get(finding_id)
        idea = {
            "title": card["title"] if card else LEGACY_TITLES.get(finding["kind"], "Idea"),
            "idea": card["idea"] if card else finding["statement"],
            "why": card["why"] if card else "",
            "step": proposal["next_step"],
            "research_question": card.get("research_question", "") if card else "",
        }
        return finding, proposal, idea

    def _update(self, key: str, record: dict[str, Any], change: Callable[[dict[str, Any]], Any]) -> Any:
        def mutate(state: dict[str, Any]) -> Any:
            current = state["deliveries"].get(key)
            if not current or current.get("review") != record["review"]:
                raise EvolveError("review_feedback_conflict")
            return change(current)
        return self.store.update(mutate)

    def _release(
        self, key: str, record: dict[str, Any], finding_id: str, stage: str, owner: str, status: str,
    ) -> None:
        def change(current: dict[str, Any]) -> None:
            entry = current.get("follow_ups", {}).get(finding_id, {}).get(stage)
            if entry and entry.get("owner") == owner and entry.get("status") in {"preparing", "sending", "creating"}:
                entry.update(status=status, lease_until=0)
                entry.pop("owner", None)
        try:
            self._update(key, record, change)
        except Exception as error:  # The original failure matters more than this cleanup.
            log.warning("idea follow-up release failed error=%s", type(error).__name__)

    def _prepare(self, record: dict[str, Any], finding: dict[str, Any], idea: dict[str, Any]) -> dict[str, Any]:
        """The paid part: web research for the public question, then the brief."""
        sources = {source["id"]: source for source in record["packet"]["sources"]}
        # Check again: the rules can be stricter now than on the day the idea was made.
        question = research_question(idea["research_question"], record["packet"])
        # Search only for the exact question that the delivered card showed the owner. A
        # card made while web search was off, or by an older build, shows none.
        if question and not any(
            part.get("finding") == finding["id"] and web_question_line(question) in (part.get("text") or "")
            for part in record.get("parts") or []
        ):
            question = ""
        research = self.research(question) if self.research and question else None
        citations = clean_citations((research or {}).get("citations"))
        packet = {
            "idea": {field: idea[field] for field in ("title", "idea", "why", "step")},
            "notes": [
                {"title": sources[item["source"]]["title"], "quote": item["quote"]}
                for item in finding["evidence"] if item["source"] in sources
            ],
            "research": {
                "text": research["text"][:MAX_RESEARCH_CHARS],
                "sources": [
                    {"number": number, "title": citation["title"], "domain": citation["domain"]}
                    for number, citation in enumerate(citations, 1)
                ],
            } if research and research.get("text") else None,
        }
        web = bool(packet["research"])
        brief = validate_brief(self.brief(packet), len(citations) if web else 0)
        citations = citations if web else []
        question = question if web else ""
        text = render_brief(
            idea["title"], brief, citations, note_links(finding, sources), web=web, question=question,
        )
        return {"text": text, "brief": brief, "citations": citations, "web": web, "question": question}

    def more(self, key: str, finding_id: str, today: date) -> dict[str, Any]:
        """Send the brief once. A delivery that may have failed is sent again from the
        saved text, so a lost Telegram reply never pays for a second brief."""
        record = self._live_record(key, today)
        if not record:
            return {"status": "unavailable"}
        finding, _, idea = self._idea(record, finding_id)
        owner, now = secrets.token_hex(12), self.clock().timestamp()

        def claim(state: dict[str, Any]) -> dict[str, Any]:
            current = state["deliveries"].get(key)
            if not current or current.get("review") != record["review"]:
                raise EvolveError("review_feedback_conflict")
            entry = current.setdefault("follow_ups", {}).setdefault(finding_id, {})
            brief = entry.get("brief") or {}
            if brief.get("status") == "sent":
                return {"status": "already", "message_id": brief.get("message_id")}
            if brief.get("status") in {"preparing", "sending"} and brief.get("lease_until", 0) > now:
                return {"status": "busy"}
            if brief.get("status") in {"sending", "uncertain"} and brief.get("text"):
                brief.update(status="sending", owner=owner, lease_until=now + LEASE_SECONDS)
                return {"status": "claimed", "resend": {
                    field: copy.deepcopy(brief.get(field)) for field in ("text", "brief", "citations", "web", "question")
                }}
            # Failed attempts count too, so retries cannot buy unlimited paid work.
            used = sum(
                (item.get("brief") or {}).get("attempts", 1)
                for day in state["deliveries"].values()
                for item in (day.get("follow_ups") or {}).values()
                if (item.get("brief") or {}).get("requested_on") == today.isoformat()
            )
            if used >= MAX_BRIEFS_PER_DAY:
                return {"status": "limit"}
            entry["brief"] = {
                "status": "preparing", "owner": owner, "lease_until": now + LEASE_SECONDS,
                "requested_on": today.isoformat(),
                "attempts": brief.get("attempts", 1) + 1 if brief.get("requested_on") == today.isoformat() else 1,
            }
            return {"status": "claimed", "resend": None}

        claimed = self.store.update(claim)
        if claimed["status"] != "claimed":
            return claimed
        prepared = claimed["resend"]
        sending = prepared is not None

        def save(current: dict[str, Any]) -> None:
            entry = current.get("follow_ups", {}).get(finding_id, {}).get("brief") or {}
            if entry.get("owner") != owner or entry.get("status") != "preparing":
                raise FollowUpError("brief_claim_lost")
            entry.update(status="sending", **prepared)

        try:
            # Keep time back, so that a failure here can still release the claim.
            with execution_budget(LEASE_SECONDS, reserve=RELEASE_RESERVE_SECONDS):
                if prepared is None:
                    prepared = self._prepare(record, finding, idea)
                    self._update(key, record, save)
                    sending = True
                message_id = self.send_html(prepared["text"], brief_keyboard(key, finding_id))
                if type(message_id) is not int or message_id <= 0:
                    raise FollowUpError("invalid_brief_delivery_receipt")
        except Exception:
            self._release(key, record, finding_id, "brief", owner, "uncertain" if sending else "failed")
            raise

        def sent(current: dict[str, Any]) -> None:
            entry = current.setdefault("follow_ups", {}).setdefault(finding_id, {})
            previous = entry.get("brief") or {}
            entry["brief"] = {
                "status": "sent", "message_id": message_id,
                "requested_on": previous.get("requested_on", today.isoformat()),
                "attempts": previous.get("attempts", 1),
                **{field: prepared.get(field) for field in ("brief", "citations", "web", "question")},
            }
            current.setdefault("feedback", {})[finding_id] = {
                "text": WANTED_DETAILS, "recorded_on": today.isoformat(), "review_on": None,
            }

        self._update(key, record, sent)
        return {"status": "sent", "message_id": message_id, **({"resent": True} if claimed["resend"] else {})}

    def issue(self, key: str, finding_id: str, message_id: object, today: date) -> dict[str, Any]:
        record = self._live_record(key, today)
        if not record:
            return {"status": "unavailable"}
        finding, _, idea = self._idea(record, finding_id)
        entry = (record.get("follow_ups") or {}).get(finding_id) or {}
        brief = entry.get("brief") or {}
        if brief.get("status") != "sent" or brief.get("message_id") != message_id:
            return {"status": "unavailable"}
        marker = f"mindme-idea:{key}:{finding_id}:{record['action_id'][:12]}"
        owner, now = secrets.token_hex(12), self.clock().timestamp()

        def claim(current: dict[str, Any]) -> dict[str, Any]:
            issue = current.setdefault("follow_ups", {}).setdefault(finding_id, {}).get("issue") or {}
            if issue.get("status") == "created":
                return {"status": "exists", "url": issue["url"], "number": issue["number"]}
            if issue.get("status") == "creating" and issue.get("lease_until", 0) > now:
                return {"status": "busy"}
            reconcile = issue.get("status") in {"creating", "uncertain"}
            current["follow_ups"][finding_id]["issue"] = {
                "status": "creating", "owner": owner, "lease_until": now + LEASE_SECONDS, "marker": marker,
            }
            return {"status": "claimed", "reconcile": reconcile}

        claimed = self._update(key, record, claim)
        if claimed["status"] != "claimed":
            return claimed

        def created(result: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
            def change(current: dict[str, Any]) -> None:
                current["follow_ups"][finding_id]["issue"] = {
                    "status": "created", "url": result["url"], "number": result["number"], "marker": marker,
                }
                current.setdefault("feedback", {})[finding_id] = {
                    "text": MADE_ISSUE, "recorded_on": today.isoformat(), "review_on": None,
                }
            return change

        try:
            # Keep time back, so that a failure here can still release the claim.
            with execution_budget(LEASE_SECONDS, reserve=RELEASE_RESERVE_SECONDS):
                found = self.find_issue(marker) if claimed["reconcile"] else None
                if found:
                    result = None
                else:
                    sources = {source["id"]: source for source in record["packet"]["sources"]}
                    notes = [
                        {"title": sources[item["source"]]["title"], "url": sources[item["source"]]["url"]}
                        for item in finding["evidence"] if item["source"] in sources
                    ]
                    notes = [note for index, note in enumerate(notes) if note["url"] not in {n["url"] for n in notes[:index]}]
                    title = f"Idea: {idea['title']}"[:120]
                    body = issue_body(
                        idea, brief["brief"], brief["citations"], notes,
                        date_key=key, marker=marker, web=brief.get("web", False), question=brief.get("question") or "",
                    )
                    if _SENSITIVE_CONTENT.search(title) or _SENSITIVE_CONTENT.search(body):
                        raise FollowUpError("issue_private_content")
                    result = self.create_issue(title, body)
        except FollowUpError as error:
            self._release(
                key, record, finding_id, "issue", owner,
                "uncertain" if str(error) == "issue_unconfirmed" else "failed",
            )
            raise
        except Exception:
            self._release(key, record, finding_id, "issue", owner, "uncertain")
            raise
        if found:
            self._update(key, record, created(found))
            return {"status": "exists", **found}
        self._update(key, record, created(result))
        return {"status": "created", **result}
