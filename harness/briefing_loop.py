"""The approval and delivery loop, with all external effects injected."""

from __future__ import annotations

import copy
import logging
import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from briefing_plan import (
    PlanError,
    RETRYABLE_PLAN_ERRORS,
    due_tasks,
    fingerprint,
    model_input,
    proposal_allowed,
    render_briefing,
    render_briefing_details,
    render_proposal,
    safe_text,
    validate_plan,
)
from briefing_state import (
    BriefingStore, StateError, is_expired, parse_reply, prune_state,
    record_transition, trim_deliveries,
)
from closure_scan import confirmed_scan, is_closure, scan_pending
from execution_budget import checkpoint
from telegram_format import TelegramHTMLReply
from weekly_plan import render_weekly_proposal

log = logging.getLogger(__name__)
_ID = re.compile(r"^[a-f0-9]{24}$")
_ACTIVE = {"pending", "accepted", "snoozed", "executing", "submitted", "uncertain"}


class LoopError(RuntimeError):
    """Safe failure code for the host; no source or message content."""


class BriefingLoop:
    def __init__(
        self,
        *,
        store: BriefingStore,
        sources: Callable[[dict[str, str], list[str]], dict[str, Any]],
        loops: Callable[[], dict[str, Any]],
        generate: Callable[[dict[str, Any]], dict[str, Any]],
        send: Callable[[str, list[list[dict[str, str]]] | None], int],
        revision: Callable[[str], str | None],
        execute: Callable[[dict[str, Any], bool], dict[str, Any]],
        extras: Callable[[list[str]], dict[str, Any]],
        send_html: Callable[[str, list[list[dict[str, str]]] | None], int] | None = None,
        knowledge_revision: Callable[[str], str | None] | None = None,
        before_claim: Callable[[dict[str, Any], dict[str, Any], date], None] | None = None,
    ) -> None:
        self.store = store
        self.sources = sources
        self.loops = loops
        self.generate = generate
        self.send = send
        self.send_html = send_html or (lambda text, keyboard: self.send(text, keyboard))
        self.revision = revision
        self.knowledge_revision = knowledge_revision or revision
        self.execute = execute
        self.extras = extras
        self.before_claim = before_claim
        self.capture_revision: Callable[[str], str | None] | None = None

    def context(
        self, today: date, sections: list[str], *, previous: dict[str, str] | None = None,
        reconcile_sources: bool = True,
    ) -> dict[str, Any]:
        state = self.store.read()
        baseline = (state.get("last_delivered") or {}).get("baseline", {})
        if previous is None:
            previous = {**baseline, **state["fingerprints"]}
        context = self.sources(previous, sections)
        for source in context.get("changes", []):
            source["change_kind"] = "modified" if source["path"] in previous else "newly_available"
        context.update({"date": today.isoformat(), "sections": sections, "tasks": []})
        context.setdefault("warnings", [])
        if "loops" in sections:
            loops = self.loops()
            context["open_loops"] = loops
            if loops.get("status") != "available":
                context["warnings"].append("I could not load the tasks. This does not mean the task list is empty.")
            else:
                context["tasks"] = loops["tasks"]["items"]
                if not all(task.get("revision") for task in context["tasks"]):
                    context["warnings"].append("I could not check the current file version for some tasks. Actions on those tasks are disabled.")
                if loops.get("complete") is False:
                    context["warnings"].append("I checked only part of the task list.")
        context["extras"] = self.extras(sections)
        context["warnings"].extend(context["extras"].get("warnings", []))
        inventory = context.get("inventory_paths")
        if inventory is not None and reconcile_sources:
            def prune(current: dict[str, Any]) -> None:
                paths = set(inventory)
                prune_state(current, inventory_paths=paths, today=today)
                metadata = [current.get("last_delivered") or {}, *current["deliveries"].values()]
                for item in metadata:
                    for field in ("baseline", "known_revisions"):
                        for path in list(item.get(field, {})):
                            if path not in paths:
                                del item[field][path]
                    if item.get("scan_cursor") not in paths:
                        item.pop("scan_cursor", None)

            self.store.update(prune, allow_tombstone_prune=True)
        return context

    def details(self, today: date, sections: list[str]) -> str:
        context = self.context(today, sections, reconcile_sources=False)
        context["warnings"] = model_input(context, [])["warnings"]
        return render_briefing_details(context, today)

    def reconcile(self, today: date | None = None, *, proposal_id: str | None = None) -> None:
        today = today or date.today()
        pending = [
            copy.deepcopy(record) for record in self.store.read()["proposals"].values()
            if record.get("status") in {"submitted", "uncertain", "executing"}
            and record.get("invalidation_reason") != "source_removed"
            and (not record.get("task_workspace") or self.before_claim is not None)
            and (proposal_id is None or record["id"] == proposal_id)
            and not scan_pending(record)
        ][:10]
        for record in pending:
            result = self.execute(record, True)
            status = result.get("status")
            if status not in {"submitted", "merged", "prepared", "conflict", "failed", "in_progress", "unknown"}:
                raise LoopError("invalid_action_receipt")

            def save(state: dict[str, Any]) -> None:
                current = state["proposals"].get(record["id"])
                if current and current.get("status") in {"submitted", "uncertain", "executing"}:
                    closure_publication = (
                        current.get("closure_scan_protocol") == 1 and is_closure(current)
                        and bool(current.get("publication_action_id"))
                    )
                    if closure_publication:
                        current["publish_result"] = result
                        if status == "merged" or (status == "submitted" and not (current.get("result") or {}).get("pr_url")):
                            current["result"] = {
                                **(current.get("result") or {}), **result, "action_id": current["action_id"],
                            }
                    else:
                        current["result"] = result
                    if status in {"merged", "prepared"}:
                        record_transition(current, "snoozed" if current.get("requested_snooze") else "completed", today)
                    elif status == "conflict":
                        record_transition(current, "invalidated", today)
                    elif status == "submitted":
                        record_transition(current, "submitted", today)
                    elif status == "failed":
                        record_transition(current, "failed", today)
                    elif status == "unknown":
                        record_transition(current, "uncertain", today)
                    elif status == "in_progress" and closure_publication:
                        record_transition(current, "uncertain", today)

            self.store.update(save)

    def deliver(self, today: date, sections: list[str]) -> str | None:
        """Deliver today's overview. Returns the text of the message this call sent or confirmed."""
        self.reconcile(today)
        context = self.context(today, sections)
        state = self.store.read()
        for identifier, delivery in state["deliveries"].items():
            if delivery.get("kind") == "weekly":
                continue
            if delivery["status"] != "sending":
                continue
            if delivery["date"] == today.isoformat() and delivery.get("revision") == context.get("revision"):
                pending = delivery.get("text")
                self._complete_delivery(identifier)
                return pending

            def abandon(current: dict[str, Any]) -> None:
                old = current["deliveries"][identifier]
                old["status"] = "abandoned"
                old.pop("text", None)
                old.pop("fingerprints", None)
                pending = current["proposals"].get(old.get("proposal_id"))
                if pending and pending["status"] == "pending":
                    pending["status"] = "expired"
                    for message_id in pending.get("message_ids", []):
                        current["messages"].pop(str(message_id), None)

            self.store.update(abandon)
        state = self.store.read()
        announced = set((state.get("last_delivered") or {}).get("announced_actions", []))
        context["results"] = [
            {"id": identifier, "url": item["result"].get("pr_url") or item["result"].get("issue_url", "")}
            for identifier, item in state["proposals"].items()
            if identifier not in announced and (item.get("result") or {}).get("status") == "merged"
        ][:5]
        context["decisions"] = [
            {key: item.get(key) for key in ("source_path", "source_digest", "status", "review_on")}
            for item in state["proposals"].values()
            if item.get("source_path") in context.get("source_revisions", {})
        ]
        memories = [
            item for item in state["memories"].values()
            if item.get("active", True)
            and item.get("source_path") in context.get("source_revisions", {})
        ]
        if not sections:
            plan = {"focus": "Good morning. Your briefing sections are switched off.", "changes": [], "proposal": None}
        else:
            packet = model_input(context, memories)
            evidence_paths = {item["path"] for item in packet["sources"]}
            context["warnings"] = packet["warnings"]
            for attempt in range(2):
                checkpoint()
                try:
                    plan = validate_plan(
                        self.generate(packet), context, today, evidence_paths=evidence_paths,
                    )
                    break
                except PlanError as error:
                    log.warning("briefing plan rejected attempt=%d code=%s", attempt + 1, error.code)
                    if attempt or error.code not in RETRYABLE_PLAN_ERRORS:
                        raise
                    packet = {**packet, "validation_feedback": error.code}
            urgent = due_tasks(context, today)
            # A task that only waits for someone else is listed as due, never chosen as the focus.
            focusable = [
                task for task in urgent
                if not task.get("waiting_for") or task.get("focus_on") == today.isoformat() or (
                    task.get("deadline") and date.fromisoformat(task["deadline"]) <= today + timedelta(days=7)
                )
            ]
            if focusable and any(section in sections for section in ("focus", "loops")):
                first = focusable[0]
                plan["focus"] = f"{first['title']}\nNext action: {first.get('next_action') or 'Review the source task.'}"
                plan["focus_path"] = first.get("path")
                plan["focus_task"] = first
        proposal = plan["proposal"]
        if proposal and not proposal_allowed(proposal, state, today):
            proposal = None
            plan["proposal"] = None
        if proposal:
            render_weekly_proposal(proposal, 1, 1)
        text, presented = render_briefing(plan, context, today)
        if proposal:
            presented.append(proposal["source_path"])
        delivery_id = fingerprint([today.isoformat(), sections, text, proposal])[:24]

        def prepare(current: dict[str, Any]) -> bool:
            previous = current["deliveries"].get(delivery_id)
            if previous:
                if previous["status"] == "sent":
                    return False
                raise LoopError("previous_delivery_uncertain")
            trim_deliveries(current)
            current["deliveries"][delivery_id] = {
                "status": "sending", "date": today.isoformat(), "message_ids": [],
                "text": text, "summary_sent": False, "revision": context.get("revision"),
                "format": "HTML",
                "proposal_id": proposal["id"] if proposal else None,
                "fingerprints": {
                    path: context["fingerprints"][path]
                    for path in presented if path in context.get("fingerprints", {})
                },
                "baseline": (
                    (current.get("last_delivered") or {}).get("baseline", {})
                    if current.get("last_delivered")
                    else context.get("fingerprints", {})
                ),
                "known_revisions": {
                    **(current.get("last_delivered") or {}).get("known_revisions", {}),
                    **context.get("processed_revisions", {}),
                },
                "scan_cursor": context.get("scan_cursor"),
                "announced_actions": sorted(announced | {item["id"] for item in context["results"]}),
            }
            if len(current["deliveries"][delivery_id]["known_revisions"]) > 1000:
                raise LoopError("source_tracking_capacity")
            if proposal:
                existing = current["proposals"].get(proposal["id"])
                if existing and existing.get("status") not in {"snoozed", "expired", "failed"}:
                    raise LoopError("proposal_changed_during_generation")
                for previous in current["proposals"].values():
                    if (
                        previous.get("source_path") == proposal["source_path"]
                        and previous.get("source_digest") == proposal["source_digest"]
                        and previous.get("id") != proposal["id"]
                        and previous.get("status") in {"expired", "snoozed", "failed"}
                    ):
                        previous["status"] = "superseded"
                        for message_id in previous.get("message_ids", []):
                            current["messages"].pop(str(message_id), None)
                current["proposals"][proposal["id"]] = proposal
            for memory in memories:
                saved = current["memories"].get(memory["id"])
                if saved:
                    saved["last_used_on"] = today.isoformat()
            return True

        if not self.store.update(prepare):
            return text  # this exact text was already sent today
        self._complete_delivery(delivery_id)
        return text

    def _complete_delivery(self, delivery_id: str) -> None:
        state = self.store.read()
        delivery = state["deliveries"][delivery_id]
        if delivery["status"] == "sent":
            return
        if not delivery.get("summary_sent"):
            sender = self.send_html if delivery.get("format") == "HTML" else self.send
            message_id = sender(delivery["text"], None)

            def record_summary(current: dict[str, Any]) -> None:
                current["deliveries"][delivery_id]["message_ids"].append(message_id)
                current["deliveries"][delivery_id]["summary_sent"] = True

            self.store.update(record_summary)
        proposal = state["proposals"].get(delivery.get("proposal_id"))
        if proposal and not proposal.get("message_ids"):
            text, keyboard = render_weekly_proposal(proposal, 1, 1)
            proposal_message = self.send_html(text, keyboard)

            def bind(current: dict[str, Any]) -> None:
                record = current["proposals"][proposal["id"]]
                record["message_ids"].append(proposal_message)
                current["messages"][str(proposal_message)] = proposal["id"]
                current["deliveries"][delivery_id]["message_ids"].append(proposal_message)

            self.store.update(bind)

        def finish(current: dict[str, Any]) -> None:
            receipt = current["deliveries"][delivery_id]
            receipt["status"] = "sent"
            current["fingerprints"].update(receipt.pop("fingerprints", {}))
            receipt.pop("text", None)
            current["last_delivered"] = {
                "id": delivery_id, "date": receipt["date"], "revision": receipt.get("revision"),
                "baseline": receipt.pop("baseline", {}),
                "known_revisions": receipt.pop("known_revisions", {}),
                "scan_cursor": receipt.pop("scan_cursor", None),
                "announced_actions": receipt.pop("announced_actions", []),
            }

        self.store.update(finish)

    def target(self, message_id: object) -> str | None:
        if type(message_id) is not int:
            return None
        return self.store.read()["messages"].get(str(message_id))

    def reply(self, proposal_id: str, text: str, today: date) -> str | TelegramHTMLReply:
        if not _ID.fullmatch(proposal_id):
            return "That proposal identifier is invalid."
        decision = parse_reply(text, today)
        intent = decision["intent"]
        state = self.store.read()
        proposal = state["proposals"].get(proposal_id)
        if not proposal or not proposal.get("source_path"):
            return "That proposal is unavailable or its source was removed. Request a new briefing."
        if proposal.get("task_workspace"):
            if self.before_claim is None:
                return "Task actions are unavailable through this handler. No action was started."
            if intent not in {"approve", "decline", "explain"}:
                return "Use approve or decline on this exact task action. To change it, prepare a new source-bound action in Tasks."
            if intent == "explain":
                return "The exact action is on the original card. Approval never grants permission for other work."
            if proposal.get("action_id"):
                return self._receipt_text(proposal)
        task_snooze = intent == "snooze" and proposal["kind"] in {"review_task", "update_task"}
        if intent == "unknown":
            return decision.get("clarification") or (
                "Reply approve, decline, why, done, 'snooze YYYY-MM-DD', "
                "'correction: ...', or 'change: ...'. No action was taken."
            )
        if intent == "explain":
            return render_proposal(proposal)
        if intent == "correct":
            correction = safe_text(decision["text"], 280)
            if proposal.get("knowledge_sources"):
                from knowledge_state import decide_write

                refs = proposal["knowledge_sources"]
                if any(self.knowledge_revision(path) != revision for path, revision in refs.items()):
                    return "The source changed. Reply to a fresh source summary before saving a correction."

                def remember_knowledge(current: dict[str, Any]) -> None:
                    decide_write(current, kind="correction", text=correction, sources=refs, today=today)
                    item = current["proposals"][proposal_id]
                    if item["status"] in {"pending", "accepted", "snoozed", "corrected"}:
                        record_transition(item, "corrected", today)

                self.store.update(remember_knowledge)
                return "Correction saved for later questions about this source. See /knowledge. No source note or action record was edited."
            identifier = fingerprint([proposal_id, correction])[:24]

            def remember(current: dict[str, Any]) -> None:
                item = current["proposals"][proposal_id]
                if identifier in current["memories"]:
                    return
                predecessors = []
                for memory in current["memories"].values():
                    if memory.get("source_path") == item["source_path"] and memory.get("active", True):
                        memory["active"] = False
                        predecessors.append(memory["id"])
                current["memories"][identifier] = {
                    "id": identifier, "kind": "correction", "text": correction,
                    "source_path": item["source_path"], "proposal_id": proposal_id,
                    "created_on": today.isoformat(), "last_used_on": today.isoformat(),
                    "active": True,
                }
                if predecessors:
                    current["memories"][identifier]["supersedes"] = predecessors[-1]
                if item["status"] in {"pending", "accepted", "snoozed", "corrected"}:
                    record_transition(item, "corrected", today)

            self.store.update(remember)
            return "Correction saved for future briefings. Existing action records are kept. No source plan was edited."
        if proposal.get("status") in {"executing", "submitted", "completed", "uncertain"}:
            return self._receipt_text(proposal)
        if intent in {"approve", "done", "change"} or task_snooze:
            if is_expired(proposal["expires_on"], today):
                return "That proposal expired. Request a fresh proposal before acting."
            revision_reader = self.knowledge_revision if proposal.get("knowledge_sources") else self.revision
            if proposal.get("dashboard_source"):
                if self.capture_revision is None:
                    return "Source-bound capture is unavailable through this handler. No action was started."
                revision_reader = self.capture_revision
            if revision_reader(proposal["source_path"]) != proposal["source_revision"]:
                self.store.update(lambda current: current["proposals"][proposal_id].update(status="invalidated"))
                return "The source changed or was removed. The old approval cannot be used. Request a fresh proposal."
            for path, revision in proposal.get("knowledge_sources", {}).items():
                if path == proposal["source_path"] and revision == proposal["source_revision"]:
                    continue
                if self.knowledge_revision(path) != revision:
                    self.store.update(lambda current: current["proposals"][proposal_id].update(status="invalidated"))
                    return "A source changed or can no longer be used. Request a fresh proposal. No action was started."
            if proposal.get("knowledge_sources") and proposal["kind"] == "research":
                from knowledge_plan import public_knowledge_question

                public_knowledge_question(decision["text"] if intent == "change" else proposal["action"]["text"])
        if intent == "change":
            revised = copy.deepcopy(proposal)
            revised["text"] = safe_text(decision["text"])
            revised["action"] = {"kind": "create_task", "text": revised["text"]}
            revised["kind"] = "create_task"
            if proposal["kind"] in {"review_task", "update_task"}:
                revised["kind"] = "update_task"
                revised["action"] = {
                    "kind": "update_task", "path": proposal["source_path"],
                    "change": {"next_action": revised["text"]},
                }
            elif proposal["kind"] == "research":
                revised["kind"] = "research"
                revised["action"]["kind"] = "research"
            revised["id"] = fingerprint([proposal_id, revised["action"]])[:24]
            revised["status"] = "pending"
            revised["message_ids"] = []
            revised.pop("activity", None)
            revised.pop("approved_on", None)
            revised.pop("action_id", None)
            revised.pop("result", None)
            revised.pop("requested_snooze", None)
            text, keyboard = render_weekly_proposal(revised, 1, 1)

            def save_revision(current: dict[str, Any]) -> bool:
                if revised["id"] in current["proposals"]:
                    return False
                if current["proposals"][proposal_id]["status"] not in {
                    "pending", "accepted", "snoozed", "declined", "corrected", "failed",
                }:
                    raise LoopError("proposal_action_already_claimed")
                record_transition(current["proposals"][proposal_id], "superseded", today)
                current["proposals"][revised["id"]] = revised
                return True

            if not self.store.update(save_revision):
                return "That revision is already recorded. Use its existing proposal message. No new action was started."
            message_id = self.send_html(text, keyboard)

            def bind_revision(current: dict[str, Any]) -> None:
                current["proposals"][revised["id"]]["message_ids"].append(message_id)
                current["messages"][str(message_id)] = revised["id"]

            self.store.update(bind_revision)
            return "Revised proposal saved. The task or plan has not changed. Approve the revision to proceed."
        if intent == "done" and proposal["kind"] not in {"review_task", "update_task"}:
            return "This proposal does not identify an existing task to complete. No task was changed."
        if intent == "decline" or (intent == "snooze" and not task_snooze):
            def record(current: dict[str, Any]) -> None:
                item = current["proposals"][proposal_id]
                if intent == "decline" and item["status"] == "declined":
                    return
                if item["status"] not in {"pending", "accepted", "snoozed", "failed"}:
                    raise LoopError("decision_conflict")
                if intent == "decline":
                    record_transition(item, "declined", today)
                elif intent == "snooze":
                    record_transition(item, "snoozed", today)
                    item["review_on"] = decision["review_on"]
            self.store.update(record)
            if intent == "snooze":
                return (
                    f"Proposal snoozed until {decision['review_on']}. "
                    "The source task's review date and hard deadline are unchanged."
                )
            if intent == "decline":
                return "Declined and saved. This unchanged proposal will not be repeated."
        if intent not in {"approve", "done"} and not task_snooze:
            return "No action was taken. Please clarify the decision."

        def claim(current: dict[str, Any]) -> dict[str, Any] | None:
            item = current["proposals"][proposal_id]
            if item["status"] not in {"pending", "accepted", "snoozed", "failed"}:
                return None
            if item.get("task_workspace") and self.before_claim is None:
                raise LoopError("task_approval_requires_task_service")
            if self.before_claim is not None:
                self.before_claim(current, item, today)
            if intent == "approve" and item["kind"] == "review_task":
                record_transition(item, "accepted", today)
                return None
            if intent == "done":
                item["action"] = {
                    "kind": "update_task", "path": item["source_path"], "change": {"status": "done"},
                }
            elif task_snooze:
                item["action"] = {
                    "kind": "update_task", "path": item["source_path"],
                    "change": {"review_on": decision["review_on"]},
                }
                item["review_on"] = decision["review_on"]
                item["requested_snooze"] = True
            record_transition(item, "executing", today)
            item["approved_on"] = today.isoformat()
            item["action_id"] = fingerprint([proposal_id, item["action"]])[:32]
            return copy.deepcopy(item)

        claimed = self.store.update(claim)
        if claimed is None:
            return self._receipt_text(self.store.read()["proposals"][proposal_id])
        result = self.execute(claimed, False)
        status = result.get("status")
        if status not in {"merged", "prepared", "submitted", "failed", "conflict", "in_progress", "unknown"}:
            raise LoopError("invalid_action_receipt")

        def save_result(current: dict[str, Any]) -> None:
            item = current["proposals"][proposal_id]
            if claimed.get("closure_scan_protocol") == 1 and (
                item.get("closure_request_id") or item.get("invalidation_reason")
            ):
                return
            item["result"] = result
            next_status = {
                "merged": "snoozed" if item.get("requested_snooze") else "completed",
                "prepared": "completed",
                "submitted": "submitted", "conflict": "invalidated",
                "failed": "failed", "in_progress": "executing", "unknown": "uncertain",
            }[status]
            record_transition(item, next_status, today)

        self.store.update(save_result)
        return self._receipt_text(self.store.read()["proposals"][proposal_id])

    @staticmethod
    def _receipt_text(proposal: dict[str, Any]) -> str:
        status = proposal.get("status")
        if proposal.get("source_status") in {"unavailable", "changed_or_removed"}:
            return "The receipt is retained, but its source is no longer current or available. Open a fresh task before acting."
        if scan_pending(proposal) and status in {"executing", "uncertain"}:
            result = proposal.get("result")
            if confirmed_scan(result):
                return (
                    "The closure check has a saved checkpoint. The task is still open. Nothing was submitted or closed. "
                    "Open Tasks to explicitly continue one bounded check."
                )
            return (
                "The closure check is not confirmed. The task is not confirmed closed. "
                "Open Tasks to check the saved progress of this same request. Do not create a replacement."
            )
        if proposal.get("task_workspace") and status == "completed":
            if proposal.get("kind") == "prepare_task":
                return "Preparation is ready to review in Tasks. It is a draft, not verified task completion."
            return "I verified the approved result. This does not verify any other real-world task outcome."
        if proposal.get("task_workspace") and proposal.get("kind") == "close_task" and status == "invalidated":
            publication = proposal.get("publish_result") or {}
            conflict = publication if publication.get("status") == "conflict" else (proposal.get("result") or {})
            if conflict.get("status") == "conflict":
                if conflict.get("error") in {"source_changed", "task_closure_source_changed"}:
                    return "The source changed. This closure requires a fresh proposal and approval."
                return (
                    "The closure was blocked. Open Tasks to inspect the saved conflict. No completed closure is confirmed. "
                    "Any new attempt needs a fresh proposal and approval."
                )
        label = {
            "accepted": "Next action selected and saved. The task remains open. Reply done only when completed.",
            "submitted": "Approved work submitted for review. Completion is not yet confirmed.",
            "completed": "Done. I checked the saved result.",
            "executing": "The approved action is in progress. A repeated reply will not start another.",
            "uncertain": "I could not confirm the result. No duplicate action will be started.",
            "invalidated": "The source changed. This action requires a fresh proposal.",
            "failed": "The approved action failed. It is not confirmed as complete.",
            "snoozed": f"Review postponed until {proposal.get('review_on')}. The deadline is unchanged.",
        }.get(status, f"Proposal status: {status}.")
        result = proposal.get("result") or {}
        link = result.get("pr_url") or result.get("issue_url") or ""
        return f"{label}\n{link}".strip()

    def memory_command(self, argument: str) -> str:
        arg = argument.strip()
        if arg.startswith("forget "):
            identifier = arg[7:].strip()
            if not _ID.fullmatch(identifier):
                return "Use /memory forget <memory-id> from /memory."
            self.store.update(lambda state: state["memories"].pop(identifier, None))
            return "Correction removed if it was still saved. Source notes are unchanged."
        if arg:
            return "Use /memory to inspect corrections, or /memory forget <memory-id>."
        records = list(self.store.read()["memories"].values())
        if not records:
            return "No learned corrections are stored."
        return "\n\n".join(
            f"{item['id']} [{item['kind']} · {'active' if item.get('active', True) else 'superseded'}]\n{item['text']}"
            for item in records
        )

    def proposals_command(self, include_history: bool = False) -> str:
        records = self.store.read()["proposals"].values()
        lines = [
            f"{item['id']} [{item['status']}]: {item.get('text', 'source removed')}\n{self._receipt_text(item)}"
            + (
                "\nRecorded observations:\n"
                + "\n".join(f"- {event['date']}: {event['status'].replace('_', ' ')}" for event in item["activity"])
                if item.get("activity") else ""
            )
            for item in records if include_history or item.get("status") in _ACTIVE
        ]
        return "\n\n".join(lines) or "No pending proposals."
