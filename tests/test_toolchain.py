# tests/test_toolchain.py
"""Every tool a task runs resolves from the flake (D.542).

contracts/toolchain.toml declares each tool, its nixpkgs attribute and any minimum version. The
gateway observes each declared tool before every task, toolchain/v1 carries what it saw, and
runs.toolchain decides: a tool outside /nix/store, one the devShell does not provide, a devShell
package the declaration omits, or a version below its minimum refuses the task before it starts.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import subprocess
import tomllib
from pathlib import Path
from types import ModuleType

from gitenv import git
from run_task import main as run
from spine import Decision, evaluate, reasons

GIT = "/nix/store/0aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-git-2.52.0"


def _module() -> ModuleType:
    assert importlib.util.find_spec("toolchain") is not None, "scripts/toolchain.py"
    return importlib.import_module("toolchain")


def _document(**changes: object) -> dict[str, object]:
    document: dict[str, object] = {
        "contract": "toolchain/v1",
        "declared": [{"name": "git", "attribute": "git", "minimum": "2.50"}],
        "devshell": ["git"],
        "observed": [
            {"name": "git", "path": f"{GIT}/bin/git", "store_path": GIT, "version": "2.52.0"}
        ],
    }
    return {**document, **changes}


def _judged(**changes: object) -> Decision:
    module = _module()
    observed = module.Toolchain.model_validate_json(json.dumps(_document(**changes)))
    decision: Decision = module.judge(observed)
    return decision


def _refused(decision: Decision, code: str) -> None:
    assert decision.action == "refuse", decision
    assert decision.reason_code == code, decision


def test_a_tool_resolved_outside_the_nix_store_is_refused() -> None:
    """D.542: a declared tool found outside /nix/store is refused."""
    outside = [{"name": "git", "path": "/usr/bin/git", "store_path": "", "version": "2.52.0"}]
    _refused(_judged(observed=outside), "ERR_TOOL_OUTSIDE_STORE")


def test_a_tool_the_devshell_does_not_provide_is_refused() -> None:
    """D.542: a declared tool the devShell does not list is refused."""
    _refused(_judged(devshell=[]), "ERR_TOOL_NOT_IN_DEVSHELL")


def test_a_devshell_package_the_declaration_omits_is_refused() -> None:
    """D.542: a devShell package contracts/toolchain.toml does not declare is refused."""
    _refused(_judged(devshell=["git", "jq"]), "ERR_DEVSHELL_UNDECLARED")


def test_a_tool_below_its_declared_minimum_is_refused() -> None:
    """D.542: a declared tool older than its minimum is refused; at the minimum it proceeds."""
    assert _judged().action == "proceed", "a declared, provided, current toolchain is refused"
    old = [{"name": "git", "path": f"{GIT}/bin/git", "store_path": GIT, "version": "2.49.1"}]
    _refused(_judged(observed=old), "ERR_TOOL_BELOW_MINIMUM")


def test_this_devshell_passes_its_own_declaration() -> None:
    """D.542: the flake's own devShell, observed here, is the toolchain the declaration names."""
    module = _module()
    observed = module.observe(module.declaration(), os.environ)
    verdict = evaluate(observed, module.SUBJECT, module.POLICY, module.ENTRYPOINT)
    assert verdict.outcome == "pass", (reasons(verdict), observed.devshell)


def test_a_source_task_repairs_an_undeclared_devshell_package() -> None:
    """D.600: the task that edits the declaration is never refused for what it is repairing."""
    assert _judged(devshell=["git", "jq"], task="source:apply").action == "proceed"
    outside = [{"name": "git", "path": "/usr/bin/git", "store_path": "", "version": "2.52.0"}]
    _refused(_judged(observed=outside, task="source:apply"), "ERR_TOOL_OUTSIDE_STORE")


def test_every_other_task_still_refuses_an_undeclared_devshell_package() -> None:
    """D.600: only the repair is let through; any other task is still refused."""
    _refused(_judged(devshell=["git", "jq"], task="test"), "ERR_DEVSHELL_UNDECLARED")


def test_the_gateway_refuses_a_task_before_it_runs(tmp_path: Path) -> None:
    """D.542: a refused toolchain stops the gateway before the task's process starts."""
    refused = _judged(devshell=[])
    marker = tmp_path / "ran"
    code = run(
        ["lint"],
        ledger=tmp_path / "runs.jsonl",
        launcher=("sh", "-c", f'touch "{marker}"', "sh"),
        declared=frozenset({"lint"}),
        read_only=frozenset({"lint"}),
        signer=None,
        toolchain=lambda: refused,
    )
    assert code == 2, code
    assert not marker.exists(), "the task ran though its toolchain was refused"


def test_the_devshell_git_imports_commit_signatures_verbatim(tmp_path: Path) -> None:
    """D.542: a signed commit keeps its SHA through fast-export and fast-import."""
    key = tmp_path / "key"
    made = subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert made.returncode == 0, made.stderr
    source, target = tmp_path / "source", tmp_path / "target"
    for repo in (source, target):
        repo.mkdir()
        assert git("init", "-q", "-b", "develop", cwd=repo).returncode == 0, repo
    signing = ("-c", "gpg.format=ssh", "-c", f"user.signingkey={key}")
    for args in (
        ("config", "user.email", "dev@example.invalid"),
        ("config", "user.name", "dev"),
        (*signing, "commit", "-q", "-S", "--allow-empty", "-m", "signed"),
    ):
        done = git(*args, cwd=source)
        assert done.returncode == 0, (args, done.stderr)
    stream = git("fast-export", "--signed-commits=verbatim", "--all", cwd=source)
    assert stream.returncode == 0, stream.stderr
    imported = git("fast-import", "--quiet", cwd=target, stdin=stream.stdout)
    assert imported.returncode == 0, imported.stderr
    before = git("rev-parse", "develop", cwd=source).stdout
    after = git("rev-parse", "develop", cwd=target).stdout
    assert before == after, "the signed commit was rewritten: its signature did not survive"


def test_a_git_below_2_54_is_refused() -> None:
    """D.626: git's declared minimum is 2.54, the first release whose fast-import re-signs."""
    root = Path(__file__).resolve().parents[1]
    declared = tomllib.loads((root / "contracts/toolchain.toml").read_text(encoding="utf-8"))
    tool = next(tool for tool in declared["tools"] if tool["name"] == "git")
    assert tool["minimum"] == "2.54", tool
    minimum = [{"name": "git", "attribute": "git", "minimum": tool["minimum"]}]
    old = [{"name": "git", "path": f"{GIT}/bin/git", "store_path": GIT, "version": "2.53.2"}]
    _refused(_judged(declared=minimum, observed=old), "ERR_TOOL_BELOW_MINIMUM")
    new = [{"name": "git", "path": f"{GIT}/bin/git", "store_path": GIT, "version": "2.54.0"}]
    assert _judged(declared=minimum, observed=new).action == "proceed"
