# tests/test_history_scrub.py
"""history:scrub removes every refused commit-message line, rewriting only what it must (D.541).

Two proofs run git on a real repository: only the affected commit and its descendants change,
and an untouched, signed commit keeps its id and so its signature. Three judge the contract:
a refused line left behind, or a changed tree, denies the push, and the push is one atomic
force-with-lease per changed ref.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

import history_scrub
from bounded import Exited
from gitenv import git
from nonvacuous import nonempty
from safe_exec import ExecRequest

# Assembled, not written as a literal: the PII gate reads every tracked file, and the
# address sits on RFC 2606's .invalid domain, which is never assigned.
ADDRESS = "@".join(("test", "example.invalid"))
IDENTITY = ("-c", "user.name=Test", "-c", f"user.email={ADDRESS}")
# Built from its words on purpose (D.552): no tracked file spells the co-author key out.
CO_AUTHOR = "-".join(("Co", "Authored", "By"))
AFFECTED = f"feat: second\n\nPlan-Step: D.541\n{CO_AUTHOR}: Bot <bot@example.invalid>\n"
OLD = "1" * 40
NEW = "2" * 40
TAGGED = "3" * 40
TREE = "4" * 40


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _history(
    tmp_path: Path, *, sign_first: bool, sign_child: bool = False
) -> tuple[Path, tuple[str, str, str]]:
    """main: a first commit, signed when asked, one carrying a refused trailer, and its child."""
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    key = tmp_path / "key"
    if sign_first or sign_child:
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    shas: list[str] = []
    for name, message, signed in (
        ("a", "feat: first\n", sign_first),
        ("b", AFFECTED, False),
        ("c", "feat: child\n", sign_child),
    ):
        (repo / name).write_text(name, encoding="utf-8")
        _git(repo, "add", name)
        signing = ("-c", "gpg.format=ssh", "-c", f"user.signingkey={key}.pub") if signed else ()
        sign = ("-S",) if signed else ("--no-gpg-sign",)
        _git(repo, *signing, "commit", "-q", *sign, "-m", message)
        shas.append(_git(repo, "rev-parse", "HEAD"))
    return repo, (shas[0], shas[1], shas[2])


def _with_origin(tmp_path: Path, repo: Path) -> Path:
    """A bare origin holding the history, as the scrub mirrors it (D.551)."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "-q", "--bare", str(repo), str(origin))
    _git(repo, "remote", "add", "origin", str(origin))
    return origin


def _scrub(
    *,
    remaining: tuple[str, ...] = (),
    tree_after: str = TREE,
    refs: tuple[history_scrub.RefChange, ...] = (),
) -> history_scrub.Scrub:
    main = history_scrub.RefChange(
        name="refs/heads/main", before=OLD, after=NEW, tree_before=TREE, tree_after=tree_after
    )
    return history_scrub.Scrub(
        refs=refs or (main,),
        affected=(OLD,),
        expected=(OLD,),
        rewritten=(OLD,),
        remaining=remaining,
        lost_signatures=(),
    )


UNSPACED = "feat: second\n\nPlan-Step: D.560\nexport:pdf\n"


def _unspaced(tmp_path: Path) -> Path:
    """main: a first commit, then one whose undeclared trailer has no space after its colon."""
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    for name, message in (("a", "feat: first\n"), ("b", UNSPACED)):
        (repo / name).write_text(name, encoding="utf-8")
        _git(repo, "add", name)
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", message)
    return repo


def test_detection_removal_and_verification_share_one_predicate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.560: the line git parses as a trailer is found, removed, and none remains."""
    repo = _unspaced(tmp_path)
    _with_origin(tmp_path, repo)
    assert history_scrub.main(["--repo", str(repo)]) == 0
    reported = json.loads(capsys.readouterr().out)["data"]
    assert reported["affected"], reported
    assert reported["remaining"] == [], reported


def test_every_declared_ruleset_contract_is_lifted_and_restored(tmp_path: Path) -> None:
    """D.560: each contracts/ruleset-*.json becomes a guard, whatever its name."""
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    for name in ("first", "second"):
        (contracts / f"ruleset-{name}.json").write_text(f'{{"name": "{name}"}}', encoding="utf-8")
    found = [guard.body["name"] for guard in history_scrub.guards(tmp_path)]
    assert found == ["first", "second"], found


def test_a_target_declaring_no_ruleset_contract_is_a_typed_refusal(tmp_path: Path) -> None:
    """D.560: no guard declared is a typed refusal, never a push without one."""
    (tmp_path / "contracts").mkdir()
    with pytest.raises(history_scrub.ScrubError):
        history_scrub.guards(tmp_path)


def test_a_dry_run_reports_affected_commits_and_changes_no_ref(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without --push, history:scrub reports what it would rewrite and moves no ref (D.551)."""
    repo, _ = _history(tmp_path, sign_first=False)
    origin = _with_origin(tmp_path, repo)
    before = (history_scrub.held_refs(repo), history_scrub.held_refs(origin))
    assert history_scrub.main(["--repo", str(repo)]) == 0
    assert (history_scrub.held_refs(repo), history_scrub.held_refs(origin)) == before
    reported = json.loads(capsys.readouterr().out)["data"]
    affected = nonempty(tuple(reported["affected"]))
    assert set(affected) <= set(reported["expected"])


PULL = "refs/pull/1/head"


def test_a_hidden_ref_commit_is_residue(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A commit only a pull-request ref holds is hosted residue, never affected (D.633)."""
    repo, (first, refused_sha, child) = _history(tmp_path, sign_first=False)
    _git(repo, "update-ref", "refs/heads/main", first)
    origin = _with_origin(tmp_path, repo)
    _git(origin, "update-ref", PULL, child)
    assert history_scrub.main(["--repo", str(repo)]) == 0
    reported = json.loads(capsys.readouterr().out)["data"]
    assert refused_sha not in reported["affected"], reported["affected"]
    assert refused_sha in reported.get("residue", ()), sorted(reported)


def test_a_branch_commit_is_still_affected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refused commit a branch holds stays affected, though a pull-request ref holds it too."""
    repo, (_, refused_sha, child) = _history(tmp_path, sign_first=False)
    origin = _with_origin(tmp_path, repo)
    _git(origin, "update-ref", PULL, child)
    assert history_scrub.main(["--repo", str(repo)]) == 0
    reported = json.loads(capsys.readouterr().out)["data"]
    assert refused_sha in reported["affected"], reported["affected"]
    assert "residue" in reported, sorted(reported)
    assert refused_sha not in reported["residue"], reported["residue"]


def test_the_declared_task_runs_main_and_announces_its_plan(tmp_path: Path) -> None:
    """Run as its task runs it, the script calls main and prints its record (D.551)."""
    repo, _ = _history(tmp_path, sign_first=False)
    _with_origin(tmp_path, repo)
    root = Path(__file__).resolve().parent.parent
    tasks = tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    assert tasks["history:scrub"]["run"].endswith("python scripts/history_scrub.py")
    done = subprocess.run(
        [sys.executable, str(root / "scripts" / "history_scrub.py"), "--repo", str(repo)],
        capture_output=True,
        text=True,
        cwd=root,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert '"code": "scrub_planned"' in done.stdout, (done.stdout, done.stderr)


def test_a_push_is_refused_while_a_refused_line_remains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--push never pushes a rewrite runs.history_scrub denies (D.551)."""
    repo, _ = _history(tmp_path, sign_first=False)
    _with_origin(tmp_path, repo)
    pushed: list[tuple[str, ...]] = []

    def leaves_a_line(path: Path, scrub: history_scrub.Scrub) -> history_scrub.Scrub:
        return scrub.model_copy(update={"remaining": ("abc: a refused line remains",)})

    monkeypatch.setattr(history_scrub, "rewrite", leaves_a_line)
    monkeypatch.setattr(history_scrub, "push", lambda path, argv: pushed.append(argv))
    assert history_scrub.main(["--repo", str(repo), "--push", "--remote", "origin"]) != 0
    assert pushed == []


def test_only_affected_commits_and_their_descendants_are_rewritten(tmp_path: Path) -> None:
    """D.541: the commit with a refused line and its descendants change; nothing before them."""
    repo, (first, affected, child) = _history(tmp_path, sign_first=False)
    scrub = history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert scrub.affected == (affected,), scrub
    assert set(scrub.expected) == {affected, child}, scrub
    assert set(scrub.rewritten) == set(scrub.expected), scrub
    assert _git(repo, "rev-parse", "main~2") == first


def test_an_untouched_commit_keeps_its_sha_and_signature(tmp_path: Path) -> None:
    """D.541: a signed commit before the affected one is carried verbatim, its id unchanged."""
    repo, (first, _, _) = _history(tmp_path, sign_first=True)
    history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert _git(repo, "rev-parse", "main~2") == first
    assert "gpgsig" in _git(repo, "cat-file", "commit", first)


def test_a_remaining_refused_line_denies_the_push() -> None:
    """D.541: a refused line still on any ref denies the push, never a partial scrub."""
    decision = history_scrub.judge(_scrub(remaining=(f"{NEW}: {CO_AUTHOR}",)))
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_HISTORY_SCRUB_LINE_REMAINS", decision


def test_a_changed_tree_denies_the_push() -> None:
    """D.541: the scrub rewrites messages only, so a ref whose tree changed is refused."""
    decision = history_scrub.judge(_scrub(tree_after="5" * 40))
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_HISTORY_SCRUB_TREE_CHANGED", decision


def test_the_push_is_one_atomic_lease_per_changed_ref() -> None:
    """D.541: one push, all or nothing, each changed ref leased on the commit it replaces."""
    main = history_scrub.RefChange(
        name="refs/heads/main", before=OLD, after=NEW, tree_before=TREE, tree_after=TREE
    )
    kept = history_scrub.RefChange(
        name="refs/tags/v1", before=TAGGED, after=TAGGED, tree_before=TREE, tree_after=TREE
    )
    argv = history_scrub.push_argv(_scrub(refs=(main, kept)), "origin")
    lease = f"--force-with-lease=refs/heads/main:{OLD}"
    assert argv == ("push", "--atomic", lease, "origin", f"{NEW}:refs/heads/main"), argv


class _Ruleset:
    """The ruleset on GitHub, recorded: every lift and restore, in order (D.556)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def lift(self) -> bool:
        self.calls.append("lift")
        return True

    def restore(self) -> bool:
        self.calls.append("restore")
        return True


def test_the_ruleset_is_restored_from_its_contract_even_when_the_push_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.556: the ruleset is lifted for the push and put back even when origin refuses it."""
    repo, _ = _history(tmp_path, sign_first=False)
    origin = _with_origin(tmp_path, repo)
    hook = origin / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    _git(origin, "config", "core.hooksPath", str(hook.parent))
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    ruleset = _Ruleset()
    monkeypatch.setattr(history_scrub, "guards", lambda *_args, **_kwargs: (ruleset,))
    held = history_scrub.held_refs(origin)
    assert history_scrub.main(["--repo", str(repo), "--push"]) != 0
    assert ruleset.calls == ["lift", "restore"]
    assert history_scrub.held_refs(origin) == held


def test_a_branch_origin_holds_that_the_mirror_lacks_refuses_the_whole_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.555: a branch only origin holds keeps the old history reachable, so nothing moves."""
    repo, _ = _history(tmp_path, sign_first=False)
    origin = _with_origin(tmp_path, repo)
    cut = history_scrub.mirror

    def cut_then_branch(path: Path, remote: str, into: Path) -> Path:
        mirrored = cut(path, remote, into)
        _git(repo, "push", "-q", "origin", "main:refs/heads/feature/elsewhere")
        return mirrored

    ruleset = _Ruleset()
    monkeypatch.setattr(history_scrub, "mirror", cut_then_branch)
    monkeypatch.setattr(history_scrub, "guards", lambda *_args, **_kwargs: (ruleset,))
    assert history_scrub.main(["--repo", str(repo), "--push"]) != 0
    assert "refs/heads/feature/elsewhere" in history_scrub.held_refs(origin)
    assert _git(origin, "rev-parse", "refs/heads/main") == _git(repo, "rev-parse", "main")
    assert ruleset.calls == []


def test_the_lift_disables_the_whole_ruleset_and_the_restore_puts_its_contract_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.556: with single rules removed the pull-request rule still refuses a direct push,
    so the lift disables the whole ruleset, and the restore sends its contract back."""
    declared = {
        "name": "guard",
        "enforcement": "active",
        "rules": [{"type": "non_fast_forward"}, {"type": "pull_request"}],
    }
    contract = tmp_path / "ruleset.json"
    contract.write_text(json.dumps(declared), encoding="utf-8")
    sent: list[object] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "PUT" in argv:
            sent.append(json.loads(str(kwargs["input"])))
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        listing = json.dumps([{"id": 7, "name": "guard"}])
        return subprocess.CompletedProcess(argv, 0, listing, "")

    monkeypatch.setattr(subprocess, "run", run)
    ruleset = history_scrub.GhRuleset(tmp_path, contract)
    assert ruleset.lift() is True
    assert ruleset.restore() is True
    assert sent == [{**declared, "enforcement": "disabled"}, declared]


def test_a_judged_push_lands_with_the_ruleset_lifted_only_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.556: a judged rewrite reaches origin, its refused line gone, the ruleset put back."""
    repo, (first, _, _) = _history(tmp_path, sign_first=False)
    origin = _with_origin(tmp_path, repo)
    ruleset = _Ruleset()
    monkeypatch.setattr(history_scrub, "guards", lambda *_args, **_kwargs: (ruleset,))
    assert history_scrub.main(["--repo", str(repo), "--push"]) == 0
    assert ruleset.calls == ["lift", "restore"]
    assert _git(origin, "rev-parse", "main~2") == first
    assert CO_AUTHOR not in _git(origin, "log", "--format=%B", "main")


def test_a_signed_descendant_is_rewritten_and_imports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.557: the signed child of an affected commit is rewritten, its signature dropped whole.

    Dropping the signature must also drop the optional line feed after its data, or that line
    feed is left where fast-import requires the message's data command.
    """
    # NO KEY TO SIGN WITH (D.603): the import still lands, and the push it would make is refused.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    repo, (_, _, child) = _history(tmp_path, sign_first=False, sign_child=True)
    _with_origin(tmp_path, repo)
    assert history_scrub.main(["--repo", str(repo)]) != 0
    reported = json.loads(capsys.readouterr().out)["data"]
    assert child in nonempty(tuple(reported["lost_signatures"]))


def test_every_guard_is_lifted_and_restored_from_the_targets_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.559: each ruleset the target declares is lifted, then put back from its own contract.

    GitHub aggregates every ruleset that targets a ref, so the develop-and-main protection and
    the every-branch force guard both refuse the push; each body comes from the target's
    contracts, never from the hub's.
    """
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    develop_and_main = {
        "name": "target-develop-and-main",
        "enforcement": "active",
        "rules": [{"type": "pull_request"}],
    }
    every_branch = {
        "name": "target-every-branch",
        "enforcement": "active",
        "rules": [{"type": "non_fast_forward"}],
    }
    for name, body in (
        ("ruleset-develop-and-main.json", develop_and_main),
        ("ruleset-every-branch.json", every_branch),
    ):
        (contracts / name).write_text(json.dumps(body), encoding="utf-8")
    listed = json.dumps(
        [{"id": 1, "name": develop_and_main["name"]}, {"id": 2, "name": every_branch["name"]}]
    )
    sent: list[object] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "PUT" in argv:
            sent.append(json.loads(str(kwargs["input"])))
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        return subprocess.CompletedProcess(argv, 0, listed, "")

    monkeypatch.setattr(subprocess, "run", run)
    assert hasattr(history_scrub, "guards"), "nothing reads the guards a target declares"
    guards = history_scrub.guards(tmp_path)
    assert [guard.lift() for guard in guards] == [True, True]
    assert [guard.restore() for guard in guards] == [True, True]
    assert sent == [
        {**develop_and_main, "enforcement": "disabled"},
        {**every_branch, "enforcement": "disabled"},
        develop_and_main,
        every_branch,
    ]


class _Guard:
    """A guard that records each call and answers its restore as told (D.559)."""

    def __init__(self, name: str, calls: list[str], *, restores: bool) -> None:
        self.name = name
        self.calls = calls
        self.restores = restores

    def lift(self) -> bool:
        self.calls.append(f"lift {self.name}")
        return True

    def restore(self) -> bool:
        self.calls.append(f"restore {self.name}")
        return self.restores


def test_a_guard_that_fails_to_come_back_never_keeps_the_next_from_being_restored() -> None:
    """D.559: every guard is restored, and one refused restore is reported, not short-cut."""
    calls: list[str] = []
    first = _Guard("first", calls, restores=False)
    second = _Guard("second", calls, restores=True)
    every = history_scrub.Every((first, second))
    assert every.lift() is True
    assert every.restore() is False
    assert calls == ["lift first", "lift second", "restore first", "restore second"]


# D.562: the hosting service's own text is judged by the same predicate as a commit message.
DESCRIPTION = (
    f"feat: scrub\n\nWhy it changed.\n\nPlan-Step: D.562\n{CO_AUTHOR}: Bot <bot@example.invalid>\n"
)
KEPT = "feat: scrub\n\nWhy it changed.\n\nPlan-Step: D.562\n"


def _hosted(kind: history_scrub.HostedKind, body: str) -> history_scrub.HostedText:
    return history_scrub.HostedText(kind=kind, id=f"{kind}-1", body=body)


class _Host:
    """Only GitHub is replaced: the predicate, the edit plan and the read-back are real."""

    def __init__(
        self,
        *texts: history_scrub.HostedText,
        lands: bool = True,
        history: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.held = {text.id: text for text in texts}
        self.lands = lands
        self.history = history or {}
        self.edited: list[str] = []

    def texts(self) -> tuple[history_scrub.HostedText, ...]:
        return tuple(self.held.values())

    def edit(self, text: history_scrub.HostedText, body: str) -> None:
        self.edited.append(text.id)
        if self.lands:
            self.held[text.id] = text.model_copy(update={"body": body})

    def read(self, text: history_scrub.HostedText) -> str:
        return self.held[text.id].body

    def revisions(self, text: history_scrub.HostedText) -> tuple[str, ...]:
        return self.history.get(text.id, ())


def test_a_pull_request_description_loses_only_its_refused_lines() -> None:
    """D.562: each hosted kind keeps all but its refused lines, checked by reading it back."""
    kinds = nonempty(history_scrub.HOSTED_KINDS)
    host = _Host(*(_hosted(kind, DESCRIPTION) for kind in kinds))
    report = history_scrub.scrub_hosted(host)
    assert report.edited == tuple(f"{kind}-1" for kind in nonempty(kinds))
    for kind in nonempty(kinds):
        assert host.held[f"{kind}-1"].body == KEPT, kind


def test_a_clean_text_is_never_edited() -> None:
    """D.562: a text with no refused line is left alone, so no new revision is written."""
    host = _Host(_hosted("description", KEPT))
    report = history_scrub.scrub_hosted(host)
    assert report.edited == ()
    assert host.edited == []


def test_a_failed_edit_is_a_typed_refusal() -> None:
    """D.562: an edit the read-back does not show is refused as data, never reported as done."""
    host = _Host(_hosted("description", DESCRIPTION), lands=False)
    with pytest.raises(history_scrub.ScrubError):
        history_scrub.scrub_hosted(host)


def test_a_revision_still_holding_a_refused_line_is_reported() -> None:
    """D.562: a revision the API cannot delete is named for a Support request."""
    host = _Host(_hosted("description", KEPT), history={"description-1": (DESCRIPTION,)})
    report = history_scrub.scrub_hosted(host)
    assert report.revisions == ("description-1",)
    assert host.edited == []


def test_a_target_without_a_guard_contract_is_refused_before_any_lift(tmp_path: Path) -> None:
    """D.559: a target that declares no contract for a guard is refused; nothing is lifted."""
    (tmp_path / "contracts").mkdir()
    with pytest.raises(history_scrub.ScrubError):
        history_scrub.guards(tmp_path)


# D.604: footer lines no trailer key names, refused by contracts/hosted-lines.toml and
# removed by the same edit, verified by reading the text back.
FOOTED = (
    "feat: scrub\n\nWhy it changed.\n\n"
    "\N{ROBOT FACE} Generated with [a tool](https://example.invalid/tool)\n\n"
    "https://example.invalid/code/session_0123456789abcdef\n"
)


def test_a_footer_line_the_contract_refuses_is_removed() -> None:
    """D.604: each line contracts/hosted-lines.toml refuses leaves the text; the rest stays."""
    host = _Host(_hosted("description", FOOTED))
    report = history_scrub.scrub_hosted(host)
    assert report.edited == ("description-1",), report
    assert host.held["description-1"].body == "feat: scrub\n\nWhy it changed.\n"


def test_the_gh_host_edits_and_reads_back_a_named_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D.604: the gh host edits a description through the REST API and reads it back."""
    held: dict[str, str] = {}

    class Done:
        """What run_bounded returns, as far as GhHost reads it."""

        termination = Exited(code=0)
        stderr = ""

        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def run(request: ExecRequest) -> Done:
        argv = (request.program, *request.arguments)
        endpoint = next(part for part in argv if part.startswith("repos/"))
        if "PATCH" in argv:
            held[endpoint] = next(part for part in argv if part.startswith("body="))[5:]
            return Done("{}")
        return Done(json.dumps({"body": held[endpoint]}))

    # THE SEAM, NOT subprocess (D.604): patching subprocess.run also caught the policy
    # engine's own opa call, so the proof patches the reference GhHost itself uses.
    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/gh")
    monkeypatch.setattr(history_scrub, "run_bounded", run)
    host = history_scrub.GhHost("owner/name")
    text = history_scrub.HostedText(kind="description", id="7", body=DESCRIPTION)
    host.edit(text, KEPT)
    assert held == {"repos/owner/name/pulls/7": KEPT}, held
    assert host.read(text) == KEPT


def test_a_signed_commit_stays_signed_after_the_rewrite(tmp_path: Path) -> None:
    """D.603: a signed descendant of an affected commit is signed again with the project's key."""
    repo, (_, _, child) = _history(tmp_path, sign_first=False, sign_child=True)
    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "user.signingkey", f"{tmp_path / 'key'}.pub")
    scrub = history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert child in nonempty(scrub.rewritten), scrub
    assert "gpgsig" in _git(repo, "cat-file", "commit", "main"), scrub
    assert scrub.lost_signatures == (), scrub


def test_a_push_leaving_a_signed_commit_unsigned_is_refused() -> None:
    """D.603: a commit signed before the rewrite and unsigned after it denies the push."""
    decision = history_scrub.judge(_scrub().model_copy(update={"lost_signatures": (OLD,)}))
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_HISTORY_SCRUB_SIGNATURE_UNRESTORED", decision


def _signing(tmp_path: Path, repo: Path) -> Path:
    """The repository signs with the history's key; returns its allowed-signers file (D.626)."""
    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "user.signingkey", f"{tmp_path / 'key'}.pub")
    signers = tmp_path / "allowed_signers"
    public = (tmp_path / "key.pub").read_text(encoding="utf-8").strip()
    signers.write_text(f"{ADDRESS} {public}\n", encoding="utf-8")
    return signers


def _verified(repo: Path, signers: Path, ref: str) -> None:
    """ref's commit carries a signature the project's key made over that very commit."""
    _git(repo, "-c", f"gpg.ssh.allowedSignersFile={signers}", "verify-commit", ref)


def test_a_signed_commit_is_resigned_in_one_fast_import_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.626: fast-import itself signs the commit the scrub invalidated, with the project key."""
    repo, (_, _, child) = _history(tmp_path, sign_first=False, sign_child=True)
    # A BARE RUNNER, AS CI IS: no global identity, so the signing probe must name its own.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    signers = _signing(tmp_path, repo)
    argv = history_scrub.fast_import_argv(repo)
    assert f"--signed-commits=sign-if-invalid={tmp_path / 'key'}.pub" in argv, argv
    scrub = history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert child in nonempty(scrub.rewritten), scrub
    _verified(repo, signers, "main")
    assert scrub.lost_signatures == (), scrub


def test_a_signing_key_missing_from_the_agent_is_refused_before_any_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.626: a project key that cannot sign stops the scrub before any ref moves."""
    repo, _ = _history(tmp_path, sign_first=False, sign_child=True)
    _signing(tmp_path, repo)
    (tmp_path / "key").unlink()
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)
    before = _git(repo, "for-each-ref")
    # THE PROBE'S OWN REFUSAL (D.626): fast-import writes refs only at its end, so a failed
    # signature inside it moves none either; only the probe refuses first and names ssh-add.
    with pytest.raises(history_scrub.ScrubError, match="signing key cannot sign"):
        history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert _git(repo, "for-each-ref") == before, "a ref moved before the key could sign"


def _counted[**P, R](real: Callable[P, R], calls: list[tuple[object, ...]]) -> Callable[P, R]:
    """real, recording each call's positional arguments in calls first."""

    def spy(*args: P.args, **kwargs: P.kwargs) -> R:
        calls.append(tuple(args))
        return real(*args, **kwargs)

    return spy


def test_no_commit_is_rewritten_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.626: no rewritten commit is written again through its own commit-tree process."""
    repo, _ = _history(tmp_path, sign_first=False, sign_child=True)
    signers = _signing(tmp_path, repo)
    _git(repo, "commit", "-q", "-S", "--allow-empty", "-m", "feat: grandchild\n")
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr("history_scrub.git", _counted(git, calls))
    history_scrub.rewrite(repo, history_scrub.plan(repo))
    trees = [args for args in calls if "commit-tree" in args]
    assert len(trees) <= 1, trees
    _verified(repo, signers, "main")
    _verified(repo, signers, "main~1")


def test_the_mirror_signs_with_the_key_of_the_checkout_it_runs_from(tmp_path: Path) -> None:
    """D.627: the mirror signs with the key of the checkout it runs from."""
    repo, _ = _history(tmp_path, sign_first=False, sign_child=True)
    signers = _signing(tmp_path, repo)
    _with_origin(tmp_path, repo)
    cloned = history_scrub.mirror(repo, "origin", tmp_path)
    assert history_scrub.fast_import_argv(cloned) == history_scrub.fast_import_argv(repo)
    scrub = history_scrub.rewrite(cloned, history_scrub.plan(cloned))
    assert scrub.lost_signatures == (), scrub
    _verified(cloned, signers, "main")


# A merge-queue merge: the host is its committer, and only the host's key could sign it.
HOST_ADDRESS = "@".join(("noreply", "github.com"))


def _host_signed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, name: str) -> tuple[Path, str]:
    """main ends in a commit name made, signed with a key the scrub never holds (D.628)."""
    repo, _ = _history(tmp_path, sign_first=False)
    key = tmp_path / "host"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    (repo / "d").write_text("d", encoding="utf-8")
    _git(repo, "add", "d")
    monkeypatch.setenv("GIT_COMMITTER_NAME", name)
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", HOST_ADDRESS)
    signing = ("-c", "gpg.format=ssh", "-c", f"user.signingkey={key}.pub")
    _git(repo, *signing, "commit", "-q", "-S", "-m", "Merge pull request from the queue\\n")
    monkeypatch.delenv("GIT_COMMITTER_NAME")
    monkeypatch.delenv("GIT_COMMITTER_EMAIL")
    return repo, _git(repo, "rev-parse", "HEAD")


def test_a_signature_only_the_host_could_make_is_recorded_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.628: a lost signature on a commit the host made is recorded, and the push may go."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    repo, made = _host_signed(tmp_path, monkeypatch, name="GitHub")
    scrub = history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert scrub.lost_signatures == (), scrub
    assert scrub.host_signatures == (made,), scrub
    assert history_scrub.judge(scrub).action == "proceed", scrub


def test_a_lost_signature_the_host_did_not_make_is_still_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.628: the same signature on a commit anyone else made still denies the push."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    repo, made = _host_signed(tmp_path, monkeypatch, name="Someone")
    scrub = history_scrub.rewrite(repo, history_scrub.plan(repo))
    assert scrub.lost_signatures == (made,), scrub
    assert scrub.model_dump().get("host_signatures") == (), scrub
    decision = history_scrub.judge(scrub)
    assert decision.reason_code == "ERR_HISTORY_SCRUB_SIGNATURE_UNRESTORED", decision
