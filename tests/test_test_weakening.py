# tests/test_test_weakening.py
"""A test is never weakened silently (F.19, GOV-002).

REAL OPA JUDGES EVERY PROOF: test-weakening/v1 carries a range's weakenings and
runs.test_weakening decides. The range proofs build a real git history, so the observation is
proven together with the rule.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import weakening
from gitenv import git
from weakening import RangeWeakening, Weakening, WeakeningException

TODAY = date(2026, 11, 28)
IDENT = ("-c", "user.name=probe", "-c", "user.email=probe")
LOCAL = weakening.ROOT / weakening.POLICY_DIR
POLICY = f"{weakening.POLICY_DIR}/test_weakening.rego"
KEPT = "def test_kept() -> None:\n    assert 1 + 1 == 2\n"
REMOVED = "\n\ndef test_removed() -> None:\n    assert 2 + 2 == 4\n"
SKIPPED = "import pytest\n\n\n@pytest.mark.skip\n" + KEPT
PERMISSIVE = "package runs.test_weakening\n\nimport rego.v1\n\ndeny := set()\n"
MUTANT = (
    '[[mutants]]\nid = "m1"\nfile = "x.py"\nbefore = "a"\nafter = "b"\n'
    'killers = ["tests/test_x.py::test_kept"]\n'
)
UNKILLED = MUTANT.replace('["tests/test_x.py::test_kept"]', "[]")
GONE = "tests/test_x.py::test_removed"


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git("add", "-A", cwd=repo)
    git(*IDENT, "commit", "-q", "-m", message, cwd=repo)
    return str(git("rev-parse", "HEAD", cwd=repo).stdout).strip()


def _range(tmp_path: Path, base: dict[str, str], head: dict[str, str]) -> RangeWeakening:
    git("init", "-q", "-b", "develop", cwd=tmp_path)
    first = _commit(tmp_path, base, "base")
    second = _commit(tmp_path, head, "head")
    return weakening.observe_range(first, second, root=tmp_path, today=TODAY)


def _judged(observed: RangeWeakening) -> tuple[str, str]:
    decision, said = weakening.judge(observed, policy=LOCAL)
    return decision.action, said


def _declared(expires: date) -> RangeWeakening:
    found = Weakening(kind="removed_proof", target=GONE)
    allowed = WeakeningException(
        kind="removed_proof", target=GONE, reason="superseded", step="F.19", expires=expires
    )
    return RangeWeakening(
        base="b", head="h", today=TODAY, policy_ref="b", found=(found,), exceptions=(allowed,)
    )


def test_a_live_exception_lets_the_range_proceed() -> None:
    """F.19, F.292: the passing case, an exception lasting past today, so each refusal bites."""
    tomorrow = TODAY.fromordinal(TODAY.toordinal() + 1)
    action, said = _judged(_declared(tomorrow))
    assert action == "proceed", said


def test_a_removed_proof_without_an_exception_is_refused(tmp_path: Path) -> None:
    """F.19: a proof present at the base and gone at the head is a weakening."""
    observed = _range(tmp_path, {"tests/test_x.py": KEPT + REMOVED}, {"tests/test_x.py": KEPT})
    action, said = _judged(observed)
    assert action != "proceed"
    assert f"removed_proof {GONE} weakens the tests" in said


def test_a_new_skip_or_xfail_without_an_exception_is_refused(tmp_path: Path) -> None:
    """F.19: a proof that newly carries a skip mark no longer proves anything."""
    observed = _range(tmp_path, {"tests/test_x.py": KEPT}, {"tests/test_x.py": SKIPPED})
    action, said = _judged(observed)
    assert action != "proceed"
    assert "new_skip tests/test_x.py::test_kept::skip weakens the tests" in said


def test_a_removed_mutant_or_killer_without_an_exception_is_refused(tmp_path: Path) -> None:
    """F.19: a mutant that loses its killer stops proving that its proof bites."""
    spec = "contracts/mutations/x.toml"
    observed = _range(tmp_path, {spec: MUTANT}, {spec: UNKILLED})
    action, said = _judged(observed)
    assert action != "proceed"
    assert f"removed_mutant {spec}#m1<-tests/test_x.py::test_kept" in said


def test_an_expired_exception_is_refused() -> None:
    """F.19: an exception declares a weakening only until its expiry date."""
    action, said = _judged(_declared(date(2026, 11, 27)))
    assert action != "proceed"
    assert "declared only by an exception that has expired" in said


def test_the_range_is_judged_with_the_base_branch_policy(tmp_path: Path) -> None:
    """F.19: a range that also empties the policy is still judged by the policy at its base."""
    policy = (LOCAL / "test_weakening.rego").read_text(encoding="utf-8")
    base = {POLICY: policy, "tests/test_x.py": KEPT + REMOVED}
    head = {POLICY: PERMISSIVE, "tests/test_x.py": KEPT}
    observed = _range(tmp_path, base, head)
    decision, said = weakening.judge(observed, root=tmp_path)
    assert decision.action != "proceed"
    assert f"removed_proof {GONE} weakens the tests" in said


def test_the_committed_exceptions_are_declared_as_data() -> None:
    """F.19: the committed exceptions file validates as test-exceptions/v1."""
    declared = weakening.committed_exceptions()
    assert declared.contract == "test-exceptions/v1"
