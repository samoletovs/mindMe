"""Content-free reading of an OpenAI Responses API result.

A structured-output call can succeed at HTTP level and still carry no usable
answer: the reply may be cut off at the token cap, withheld by a content filter,
refused, or have failed on the service side. The SDK folds every one of those into
an empty or partial ``output_text``, so a JSON parse error alone cannot say which
happened.

Only fixed codes and counts are read here. Model text, refusal text and service
error messages can echo private packet content, so they are never read, kept or
logged (AGENTS.md rule 1).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")


def _code(value: Any) -> str:
    """A short snake_case service code, "other" if it is not one, "-" if absent."""
    if not isinstance(value, str):
        return "-"
    lowered = value.lower()
    return lowered if _CODE.fullmatch(lowered) else "other"


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _shown(value: int | None) -> str:
    return "-" if value is None else str(value)


def _refused(response: Any) -> bool:
    output = getattr(response, "output", None)
    if not isinstance(output, (list, tuple)):
        return False
    for item in output:
        parts = getattr(item, "content", None)
        if (
            getattr(item, "type", None) == "message" and isinstance(parts, (list, tuple))
            and any(getattr(part, "type", None) == "refusal" for part in parts)
        ):
            return True
    return False


@dataclass(frozen=True)
class ResponseOutcome:
    status: str
    reason: str
    refused: bool
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None

    @property
    def defect(self) -> str | None:
        """Why the model's answer is unusable, or None when it signalled no problem.

        "truncated" covers any incomplete answer other than a content filter, since
        the cap is the usual cause. An unknown status is not a defect: callers still
        validate the text itself.
        """
        if self.refused:
            return "refused"
        if self.status == "incomplete":
            return "content_filtered" if self.reason == "content_filter" else "truncated"
        if self.status in {"failed", "cancelled"}:
            return "failed"
        return None

    def describe(self) -> str:
        return (
            f"status={self.status} reason={self.reason} refused={'yes' if self.refused else 'no'} "
            f"input_tokens={_shown(self.input_tokens)} output_tokens={_shown(self.output_tokens)} "
            f"reasoning_tokens={_shown(self.reasoning_tokens)}"
        )


_FENCE = re.compile(r"\A```[a-zA-Z]*\s*\n(.*)\n\s*```\Z", re.DOTALL)
_DECODER = json.JSONDecoder(strict=False)


@dataclass(frozen=True)
class ParsedObject:
    """A JSON object read from a reply, and how it was read, without any of its text.

    ``via`` is "direct" for a plain parse; otherwise it names the tolerance that was
    needed ("trailing_data", "fenced"). ``error`` is a snake_case form of the
    JSON decoder's fixed message (for example "extra_data", "expecting_value") with
    its character position, which say what broke but never what was written.
    """

    value: dict | None
    via: str
    error: str
    position: int | None
    length: int
    parts: int

    def describe(self) -> str:
        return (
            f"via={self.via} error={self.error} pos={_shown(self.position)} "
            f"length={self.length} parts={self.parts}"
        )


def _text_parts(response: Any) -> list[str]:
    output = getattr(response, "output", None)
    if not isinstance(output, (list, tuple)):
        return []
    parts = []
    for item in output:
        if getattr(item, "type", None) != "message":
            continue
        for part in getattr(item, "content", None) or ():
            text = getattr(part, "text", None)
            if getattr(part, "type", None) == "output_text" and isinstance(text, str):
                parts.append(text)
    return parts


def _decode(text: str) -> tuple[dict | None, str, str, int | None]:
    body = text.strip().lstrip("\ufeff")
    via = "direct"
    fenced = _FENCE.match(body)
    if fenced:
        body, via = fenced.group(1).strip(), "fenced"
    if not body:
        return None, via, "empty", None
    try:
        value, end = _DECODER.raw_decode(body)
    except json.JSONDecodeError as exc:
        return None, via, _code(re.sub(r"[^a-z0-9]+", "_", exc.msg.lower()).strip("_")), exc.pos
    if not isinstance(value, dict):
        return None, via, "not_an_object", None
    if body[end:].strip():
        return value, "trailing_data" if via == "direct" else via, "extra_data", end
    return value, via, "-", None


def parse_json_object(response: Any) -> ParsedObject:
    """Read the structured answer as a JSON object, tolerating only shapes that keep it whole.

    Strict structured output can still come back as fenced JSON, as raw control
    characters inside strings, or with text after a complete top-level object. Each is
    accepted only when the reply starts with a complete object; the caller still
    validates it against the schema. Output parts are counted, never parsed one by one,
    because a single part can hold an inner object of an incomplete reply.
    """
    text = getattr(response, "output_text", None)
    text = text if isinstance(text, str) else ""
    value, via, error, position = _decode(text)
    return ParsedObject(value, via, error, position, len(text), len(_text_parts(response)))


def inspect_response(response: Any) -> ResponseOutcome:
    """Summarise a Responses API result without reading any model-written text.

    Unexpected shapes, such as the test doubles that stand in for the SDK, read as
    an unknown status with no counts rather than raising.
    """
    status = _code(getattr(response, "status", None))
    reason = _code(getattr(getattr(response, "incomplete_details", None), "reason", None))
    if reason == "-":
        reason = _code(getattr(getattr(response, "error", None), "code", None))
    usage = getattr(response, "usage", None)
    return ResponseOutcome(
        status="unknown" if status == "-" else status,
        reason=reason,
        refused=_refused(response),
        input_tokens=_count(getattr(usage, "input_tokens", None)),
        output_tokens=_count(getattr(usage, "output_tokens", None)),
        reasoning_tokens=_count(getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None)),
    )
