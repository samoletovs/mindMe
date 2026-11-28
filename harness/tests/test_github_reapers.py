"""Unit tests for github_reapers — the Azure-timer poller that replaces the
reapers' idle GitHub Actions polling.

All GitHub REST access is mocked (FakeClient); no network, no real PAT, per the
testing convention "mock external dependencies — never call real API services".
"""

from __future__ import annotations

import pytest

import github_reapers as gr


# --- test doubles -----------------------------------------------------------


class FakeResponse:
    def __init__(self, status_code: int = 200, json_data: object = None) -> None:
        self.status_code = status_code
        self._json = [] if json_data is None else json_data

    def json(self) -> object:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _parse_repo(url: str) -> tuple[str, list[str]]:
    """Split a GitHub API URL into ('owner/name', [remaining path segments])."""
    tail = url.split("/repos/", 1)[1]
    parts = tail.split("/")
    return f"{parts[0]}/{parts[1]}", parts[2:]


class FakeClient:
    """Routes GitHub REST calls to canned fixtures and records dispatches."""

    def __init__(
        self,
        prs: dict[str, list[dict]] | None = None,
        files: dict[tuple[str, int], list[dict]] | None = None,
        contents: dict[tuple[str, str], list[dict]] | None = None,
        fail_repos: set[str] | None = None,
    ) -> None:
        self.prs = prs or {}
        self.files = files or {}
        self.contents = contents or {}
        self.fail_repos = fail_repos or set()
        self.dispatched: list[tuple[str, str]] = []

    def get(self, url: str, headers=None, params=None) -> FakeResponse:
        repo, rest = _parse_repo(url)
        if repo in self.fail_repos:
            return FakeResponse(500)
        if rest == ["pulls"]:
            return FakeResponse(200, self.prs.get(repo, []))
        if len(rest) >= 3 and rest[0] == "pulls" and rest[2] == "files":
            return FakeResponse(200, self.files.get((repo, int(rest[1])), []))
        if rest and rest[0] == "contents":
            path = "/".join(rest[1:])
            data = self.contents.get((repo, path))
            return FakeResponse(404) if data is None else FakeResponse(200, data)
        return FakeResponse(404)

    def post(self, url: str, headers=None, json=None) -> FakeResponse:
        repo, rest = _parse_repo(url)
        # rest == ["actions", "workflows", "<file>.yml", "dispatches"]
        self.dispatched.append((repo, rest[2]))
        return FakeResponse(204)


def _agent_pr(number: int, title: str, ref: str = "copilot/x") -> dict:
    return {"number": number, "title": title, "user": {"login": "copilot-swe-agent"}, "head": {"ref": ref}}


def _owner_opened_pr(
    number: int,
    title: str = "Weekly digest",
    ref: str = "copilot/digest-week",
    assignees: tuple[str, ...] = ("owner", "Copilot"),
    head_repo: str | None = "owner/vault",
    base_repo: str = "owner/vault",
) -> dict:
    """A PR the agent opened as the account that assigned it (the current shape)."""
    return {
        "number": number,
        "title": title,
        "user": {"login": "owner"},
        "head": {"ref": ref, "repo": {"full_name": head_repo} if head_repo else None},
        "base": {"ref": "main", "repo": {"full_name": base_repo}},
        "assignees": [{"login": login} for login in assignees],
    }


# --- pure helpers -----------------------------------------------------------


def test_is_agent_recognizes_copilot_logins():
    assert gr._is_agent("copilot-swe-agent")
    assert gr._is_agent("app/copilot-swe-agent")
    assert gr._is_agent("Copilot")


def test_is_agent_rejects_human_login():
    assert not gr._is_agent("samoletovs")


def test_is_agent_pr_accepts_agent_author_and_owner_opened_agent_branch():
    assert gr._is_agent_pr(_agent_pr(1, "dig: x"))
    assert gr._is_agent_pr(_owner_opened_pr(2), accept_assigned=True)


def test_is_agent_pr_trusts_only_the_author_unless_the_target_opts_in():
    assert gr._is_agent_pr(_agent_pr(1, "dig: x"), accept_assigned=False)
    assert not gr._is_agent_pr(_owner_opened_pr(2))


@pytest.mark.parametrize(
    "overrides",
    [
        {"assignees": ("owner",)},  # Copilot not assigned
        {"assignees": ()},
        {"assignees": ("copilot-swe-agent",)},  # only the exact Copilot assignee counts
        {"ref": "docs/digest-week"},  # not a copilot/ branch
        {"ref": "copilot-digest"},
        {"head_repo": "someone/vault"},  # cross-repository (fork) PR
        {"head_repo": None},  # deleted fork
    ],
)
def test_is_agent_pr_rejects_owner_prs_missing_part_of_the_rule(overrides):
    assert not gr._is_agent_pr(_owner_opened_pr(3, **overrides), accept_assigned=True)


def test_open_agent_prs_includes_prs_the_agent_opens_as_the_assigning_account():
    client = FakeClient(prs={"owner/vault": [
        _agent_pr(1, "dig: legacy author"),
        _owner_opened_pr(2, ref="copilot/digest-2026-11-25"),
        _owner_opened_pr(3, assignees=("owner",)),
        _owner_opened_pr(4, head_repo="someone/vault"),
        _owner_opened_pr(5, ref="feature/digest"),
        _owner_opened_pr(6, title="[WIP] Weekly digest"),
    ]})
    assert gr._open_agent_prs(client, "owner/vault", "tok", accept_assigned=True) == [
        (1, "dig: legacy author", "copilot/x"),
        (2, "Weekly digest", "copilot/digest-2026-11-25"),
    ]
    assert gr._open_agent_prs(client, "owner/vault", "tok") == [
        (1, "dig: legacy author", "copilot/x"),
    ]


def test_poll_dispatches_for_a_finished_owner_opened_agent_pr(monkeypatch):
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    target = gr.ReaperTarget("newsletter", "owner/vault", "newsletter-reaper.yml", "main",
                             "agent_pr", path_prefixes=("areas/agents/newsletters/",),
                             accept_assigned_agent_prs=True)
    monkeypatch.setattr(gr, "TARGETS", (target,))
    client = FakeClient(
        prs={"owner/vault": [_owner_opened_pr(7)]},
        files={("owner/vault", 7): [{"filename": "areas/agents/newsletters/digest/no-18.md"}]},
    )
    summary = gr.run_reaper_poll(client=client)
    assert client.dispatched == [("owner/vault", "newsletter-reaper.yml")]
    assert summary["results"] == {"newsletter": "dispatched"}


def test_poll_keeps_the_identity_rule_per_target_on_a_shared_repo(monkeypatch):
    # An author-only target polled first must not hide the PR from an opted-in target.
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    files = ("areas/agents/newsletters/",)
    author_only = gr.ReaperTarget("a", "owner/vault", "a.yml", "main", "agent_pr", path_prefixes=files)
    opted_in = gr.ReaperTarget("b", "owner/vault", "b.yml", "main", "agent_pr", path_prefixes=files,
                               accept_assigned_agent_prs=True)
    monkeypatch.setattr(gr, "TARGETS", (author_only, opted_in))
    client = FakeClient(
        prs={"owner/vault": [_owner_opened_pr(8)]},
        files={("owner/vault", 8): [{"filename": "areas/agents/newsletters/digest/no-19.md"}]},
    )
    summary = gr.run_reaper_poll(client=client)
    assert summary["results"] == {"a": "idle", "b": "dispatched"}
    assert client.dispatched == [("owner/vault", "b.yml")]


def test_poll_dispatches_owner_opened_promotions_only_where_the_reaper_trusts_them(monkeypatch):
    """The family promote reaper still trusts only the agent as the PR author, so
    dispatching it for an agent PR opened as the assigning account would bill a run
    that merges nothing, every poll. The knowledge-base promote reaper trusts both."""
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    promote = next(t for t in gr.TARGETS if t.key == "promote")
    family = next(t for t in gr.TARGETS if t.key == "family-promote")

    def promotion(repo: str) -> dict:
        return _owner_opened_pr(9, title="promote: heat pumps", ref="copilot/promote-1",
                                head_repo=repo, base_repo=repo)

    client = FakeClient(
        prs={promote.repo: [promotion(promote.repo)], family.repo: [promotion(family.repo)]},
        files={
            (promote.repo, 9): [{"filename": "wiki/heat-pumps.md"}],
            (family.repo, 9): [{"filename": "knowledge/heat-pumps.md"}, {"filename": "log.md"}],
        },
    )
    summary = gr.run_reaper_poll(client=client)
    assert summary["results"]["promote"] == "dispatched"
    assert summary["results"]["family-promote"] == "idle"
    assert client.dispatched == [(promote.repo, promote.workflow)]


def test_is_finished_title_rejects_wip():
    assert not gr._is_finished_title("[WIP] dig: something")
    assert not gr._is_finished_title("WIP: promote foo")


def test_is_finished_title_accepts_normal_title():
    assert gr._is_finished_title("dig: how do heat pumps scale")


def test_all_under_prefixes_true_when_every_path_matches():
    paths = ["areas/agents/research/a.md", "areas/agents/research/index.md"]
    assert gr._all_under_prefixes(paths, ("areas/agents/research/",))


def test_all_under_prefixes_false_when_a_path_escapes():
    paths = ["wiki/a.md", "scripts/evil.sh"]
    assert not gr._all_under_prefixes(paths, ("wiki/",))


def test_all_under_prefixes_false_on_empty_diff():
    assert not gr._all_under_prefixes([], ("wiki/",))


def test_outbox_has_md_detects_markdown_file():
    entries = [{"type": "file", "name": "theme-x.md"}]
    assert gr._outbox_has_md(entries)


def test_outbox_has_md_ignores_non_markdown():
    entries = [{"type": "file", "name": ".gitkeep"}, {"type": "dir", "name": "sub"}]
    assert not gr._outbox_has_md(entries)


def test_pr_matches_requires_title_prefix():
    target = gr.ReaperTarget("promote", "r", "w.yml", "main", "agent_pr",
                             path_prefixes=("wiki/",), title_prefix="promote:")
    assert gr._pr_matches(target, "promote: foo", "copilot/x", ["wiki/a.md"])
    assert not gr._pr_matches(target, "dig: foo", "copilot/x", ["wiki/a.md"])


def test_pr_matches_requires_branch_prefix():
    target = gr.ReaperTarget("dispatch", "r", "w.yml", "main", "agent_pr",
                             path_prefixes=("areas/agents/newsletters/",),
                             branch_prefix="copilot/dispatch")
    files = ["areas/agents/newsletters/x.md"]
    assert gr._pr_matches(target, "digest", "copilot/dispatch-abc", files)
    assert not gr._pr_matches(target, "digest", "copilot/other", files)


def test_family_promote_matches_a_real_promotion_pr():
    """familyVault promotions land under knowledge/ and touch the root register + log.

    The target used to list ``wiki/``, left over from before familyVault renamed that
    folder. Because every changed path has to match, the guard could never fire again and
    the reaper simply stopped - no error, just PRs sitting open. Pin the shape of a real
    promotion so a future rename fails here rather than in silence.
    """
    target = next(t for t in gr.TARGETS if t.key == "family-promote")
    files = ["knowledge/wiki/places/home/appliances.md", "index.md", "log.md"]
    assert gr._pr_matches(target, "promote: Bosch appliances", "copilot/promote-1", files)
    # ...and still refuses a PR that reaches outside the knowledge roots.
    assert not gr._pr_matches(
        target, "promote: sneaky", "copilot/promote-2", ["knowledge/a.md", "scripts/evil.sh"]
    )


# --- run_reaper_poll --------------------------------------------------------


def test_poll_dispatches_dig_when_finished_research_pr_present(monkeypatch):
    # Arrange
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    client = FakeClient(
        prs={"samoletovs/mindVault": [_agent_pr(1, "dig: heat pumps")]},
            files={("samoletovs/mindVault", 1): [{"filename": "areas/agents/research/2026-07-21-x.md"}]},
    )
    # Act
    summary = gr.run_reaper_poll(client=client)
    # Assert — only the dig reaper fires; the other mindVault reapers stay idle.
    assert ("samoletovs/mindVault", "dig-reaper.yml") in client.dispatched
    assert summary["results"]["dig"] == "dispatched"
    assert summary["results"]["newsletter"] == "idle"
    assert summary["dispatched"] == 1


def test_poll_dispatches_promote_forward_when_outbox_nonempty(monkeypatch):
    # Arrange
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    client = FakeClient(
        contents={("samoletovs/mindVault", "wiki/_promotions/outbox"): [{"type": "file", "name": "x.md"}]},
    )
    # Act
    summary = gr.run_reaper_poll(client=client)
    # Assert
    assert ("samoletovs/mindVault", "promote-forward.yml") in client.dispatched
    assert summary["results"]["promote-forward"] == "dispatched"


def test_poll_is_idle_when_nothing_pending(monkeypatch):
    # Arrange
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    client = FakeClient()
    # Act
    summary = gr.run_reaper_poll(client=client)
    # Assert
    assert client.dispatched == []
    assert summary["dispatched"] == 0
    assert all(state == "idle" for state in summary["results"].values())


def test_poll_isolates_a_failing_repo(monkeypatch):
    # Arrange — familyVault is unreachable; mindVault targets must still resolve.
    monkeypatch.setenv("REAPER_GITHUB_TOKEN", "tok")
    client = FakeClient(fail_repos={"samoletovs/familyVault"})
    # Act
    summary = gr.run_reaper_poll(client=client)
    # Assert
    assert summary["results"]["family-promote"] == "error"
    assert summary["results"]["dig"] == "idle"
    assert summary["errors"] == 1


def test_poll_skips_cleanly_without_a_token(monkeypatch):
    # Arrange
    monkeypatch.delenv("REAPER_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("DIG_GITHUB_TOKEN", raising=False)
    # Act
    summary = gr.run_reaper_poll()
    # Assert
    assert summary["skipped"] == "no_token"
    assert summary["dispatched"] == 0
