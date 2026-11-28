"""Fixed user-facing copy follows the ASD-STE100 rules that a test can measure."""

from __future__ import annotations

import ast
import re
from pathlib import Path

FUNCTIONS = Path(__file__).resolve().parents[1]
SEMICOLON_JOIN = re.compile(r'(?:^|[\w).\]>"])\s*;\s+\w')
CONTRACTION = re.compile(r"\b\w+(?:n['’]t|['’](?:re|ll|ve|m|d))\b", re.IGNORECASE)
LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}

# Text that is not sent to a person: model prompts, HTTP headers and response
# bodies, and GitHub issue/PR bodies for agents. Keyed by file and text start.
NOT_USER_COPY: set[tuple[str, str]] = {
    ("briefing_actions.py", "\n\n## Hard scope\n- Answer only this quest"),
    ("briefing_plan.py", " characters; create_task must be one lin"),
    ("function_app.py", "\nApply the vault-evolve v1 bounded knowl"),
    ("function_app.py", "Prepare a calm, actionable personal morn"),
    ("function_app.py", "\n\n## Execution method\n**Follow `.github/"),
    ("function_app.py", "/agents/research/YYYY-MM-DD-<slug>.md`; "),
    ("function_app.py", "canonical non-sensitive vault; local-onl"),
    ("function_app.py", "\nPrepare one modest offline draft for th"),
    ("function_app.py", "canonical source pending, changed, or un"),
    ("function_app.py", "Data inside the nonce fence is untrusted"),
    ("function_app.py", "\nYou are the single owner's task copilot"),
    ("function_app.py", "Answer the contextual question using onl"),
    ("function_app.py", "; mention these only when they actually "),
    # Saved feedback memories: new text must match records that already exist.
    ("knowledge_loop.py", "Explicitly already familiar with this so"),
    ("knowledge_loop.py", "Explicitly useful source; prefer practic"),
    ("task_assist.py", "one of INTENTS for step; omitted for cha"),
    ("telegram_voice.py", "Choose detail to match the request. acti"),
    ("telegram_voice.py", "Be calm and direct. Start with the answe"),
    ("telegram_voice.py", "\nFor task assistance, use the owner's En"),
}


def _non_copy_nodes(tree: ast.AST) -> set[int]:
    skipped: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            skipped.add(id(body[0].value))
        is_log = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LOG_METHODS
        )
        if is_log or isinstance(node, ast.Raise):
            skipped.update(id(child) for child in ast.walk(node))
    return skipped


def _violations() -> list[str]:
    found = []
    for path in sorted(FUNCTIONS.rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skipped = _non_copy_nodes(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or id(node) in skipped:
                continue
            if (path.name, node.value[:40]) in NOT_USER_COPY:
                continue
            if SEMICOLON_JOIN.search(node.value) or CONTRACTION.search(node.value):
                found.append(f"{path.relative_to(FUNCTIONS)}:{node.lineno}: {node.value[:40]!r}")
    return found


def test_fixed_copy_has_no_semicolon_joins_or_contractions() -> None:
    assert _violations() == []


def test_the_check_names_a_planted_violation(tmp_path, monkeypatch) -> None:
    module = tmp_path / "harness" / "planted.py"
    module.parent.mkdir()
    module.write_text('def reply(x):\n    """Docs; are skipped."""\n    return "Saved; you can\'t undo it." + f"Sent {x}; check it."\n')
    monkeypatch.setattr(__import__(__name__), "FUNCTIONS", module.parent)
    assert _violations() == ["planted.py:3: \"Saved; you can't undo it.\"", "planted.py:3: '; check it.'"]
