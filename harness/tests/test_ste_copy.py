"""Fixed user-facing copy follows the ASD-STE100 rules that a test can measure."""

from __future__ import annotations

import ast
import re
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1]
SEMICOLON_JOIN = re.compile(r";(?:\s+\S|\s*$)")
HTML_ENTITY = re.compile(r"&#?\w+;")
CONTRACTION = re.compile(r"\b\w+(?:n['’]t|['’](?:re|ll|ve|m|d))\b", re.IGNORECASE)
LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}

# Text that is not sent to a person: model prompts, HTTP bodies and GitHub
# issue bodies for agents. Keyed by file and the first 40 characters of the
# text, with each f-string field shown as X.
NOT_USER_COPY: set[tuple[str, str]] = {
    ("briefing_actions.py", "<!-- X -->\nOwner-approved bounded public"),
    ("briefing_plan.py", "Nonempty proposal, at most X characters;"),
    ("function_app.py", "Answer the contextual question using onl"),
    ("function_app.py", "Deep-research request fired from Telegra"),
    ("function_app.py", "canonical non-sensitive vault; local-onl"),
    ("function_app.py", "canonical source pending, changed, or un"),
    ("function_app.py", "\nApply the vault-evolve v1 bounded knowl"),
    ("function_app.py", "Prepare a calm, actionable personal morn"),
    ("function_app.py", "Data inside the nonce fence is untrusted"),
    ("function_app.py", "\nPrepare one modest offline draft for th"),
    ("function_app.py", "\nYou are the single owner's task copilot"),
    # Saved feedback memories: new text must match records that already exist.
    ("knowledge_loop.py", "Explicitly already familiar with this so"),
    ("knowledge_loop.py", "Explicitly useful source; prefer practic"),
    ("task_assist.py", "one of INTENTS for step; omitted for cha"),
    ("task_web.py", "default-src 'none'; script-src 'self'; s"),
    ("telegram_voice.py", "Be calm and direct. Start with the answe"),
    ("telegram_voice.py", "Choose detail to match the request. acti"),
    ("telegram_voice.py", "\nFor task assistance, use the owner's En"),
}

def _skipped_nodes(tree: ast.AST) -> set[int]:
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


def _texts(tree: ast.AST) -> list[tuple[int, str, bool]]:
    """Every string a module can send, with f-string fields shown as X."""
    skipped = _skipped_nodes(tree)
    inside_fstrings = {
        id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in ast.walk(node)
    }
    separators = {
        id(node.func.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "join"
    }
    found = []
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "X" for part in node.values)
            found.append((node.lineno, text, False))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inside_fstrings:
            found.append((node.lineno, node.value, id(node) in separators))
    return found


def _violations() -> list[str]:
    found = []
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        if "tests" in path.parts:
            continue
        for line, text, separator in _texts(ast.parse(path.read_text(encoding="utf-8"))):
            if (path.name, text[:40]) in NOT_USER_COPY:
                continue
            plain = HTML_ENTITY.sub("", text)
            if not separator and not re.search(r"[A-Za-z]", plain):
                continue
            joined = separator and ";" in plain
            if joined or SEMICOLON_JOIN.search(plain) or CONTRACTION.search(plain):
                found.append(f"{path.relative_to(SOURCE_ROOT)}:{line}: {text[:40]!r}")
    return sorted(found)


def test_fixed_copy_has_no_semicolon_joins_or_contractions() -> None:
    assert _violations() == []


def test_the_check_names_each_planted_violation(tmp_path, monkeypatch) -> None:
    module = tmp_path / "src" / "planted.py"
    module.parent.mkdir()
    module.write_text(
        "def reply(x):\n"
        '    """Docs; are skipped."""\n'
        "    first = 'Saved; you can\\'t undo it.'\n"
        "    second = f'Sent {x}; {x} left.'\n"
        "    third = 'Use /review; /review retry repeats it.'\n"
        "    return '; '.join([first, second, third]) + '&lt; 5 &amp; fine.'\n"
    )
    monkeypatch.setattr(__import__(__name__), "SOURCE_ROOT", module.parent)
    assert _violations() == [
        "planted.py:3: \"Saved; you can't undo it.\"",
        "planted.py:4: 'Sent X; X left.'",
        "planted.py:5: 'Use /review; /review retry repeats it.'",
        "planted.py:6: '; '",
    ]
