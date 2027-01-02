# tests/test_access_join.py
"""access:join adds the signed-in caller to one declared county group, and only that (F.291).

THE TASK ITSELF IS DRIVEN: each proof calls main() with a bundle declaration written to a
temporary root and only the databricks reading and the membership patch faked, then reads the
exit code, the refusal named, and the patches the task sent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from access_join import BUNDLE, GROUPS_ENDPOINT, main

DECLARED = """
variables:
  harju_group: {default: harju_readers}
  other_group: {default: other_counties_readers}
  operators_group: {default: pipeline_operators}
  reader_principal: {default: cscie103_final_group5_readers}
targets:
  prod:
    variables:
      harju_group: harju_readers_gh
      other_group: other_counties_readers_gh
      operators_group: pipeline_operators_gh
      reader_principal: cscie103_final_group5_readers_gh
"""
GROUPS = {
    "cscie103_final_group5_readers_gh": "10",
    "harju_readers_gh": "11",
    "other_counties_readers_gh": "12",
    "pipeline_operators_gh": "13",
}


def _join(
    root: Path, *args: str, held: tuple[str, ...] = (), declared: str = DECLARED
) -> tuple[int, list[tuple[str, ...]]]:
    """Run access:join with the caller in held, returning its exit code and the patches sent."""
    (root / BUNDLE).write_text(declared, encoding="utf-8")
    sent: list[tuple[str, ...]] = []

    def read(argv: tuple[str, ...]) -> str:
        if argv[:2] == ("current-user", "me"):
            return json.dumps({"id": "7", "groups": [{"display": g} for g in held]})
        listed = [{"displayName": name, "id": gid} for name, gid in GROUPS.items()]
        return json.dumps({"Resources": listed})

    code = main(list(args), root=root, read=read, write=sent.append)
    return code, sent


def _said(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out or "{}").get("message", ""))


def test_a_caller_joins_one_declared_county_group(tmp_path: Path) -> None:
    """F.291: the caller's id is added to the Harju group the prod target declares, once."""
    code, sent = _join(tmp_path, "prod", "harju", held=("cscie103_final_group5_readers_gh",))
    assert code == 0, sent
    assert len(sent) == 1, sent
    assert sent[0][:3] == ("api", "patch", f"{GROUPS_ENDPOINT}/11"), sent
    patch = json.loads(sent[0][-1])
    assert patch["Operations"] == [{"op": "add", "path": "members", "value": [{"value": "7"}]}]
    both = ("cscie103_final_group5_readers_gh", "harju_readers_gh")
    code, sent = _join(tmp_path, "prod", "harju", held=both)
    assert (code, sent) == (0, []), sent


def test_the_operators_group_and_an_undeclared_group_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.291: an undeclared county or target, or the operators group, joins nothing."""
    code, sent = _join(tmp_path, "prod", "tallinn")
    assert (code != 0, sent) == (True, []), sent
    assert "ERR_ACCESS_JOIN_UNDECLARED" in _said(capsys)
    code, sent = _join(tmp_path, "staging", "harju")
    assert (code != 0, sent) == (True, []), sent
    assert "ERR_ACCESS_JOIN_UNDECLARED" in _said(capsys)
    borrowed = DECLARED.replace("group: harju_readers_gh", "group: pipeline_operators_gh")
    code, sent = _join(tmp_path, "prod", "harju", declared=borrowed)
    assert (code != 0, sent) == (True, []), sent
    assert "ERR_ACCESS_JOIN_OPERATORS" in _said(capsys)


def test_a_caller_in_the_other_county_group_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.291: a caller in both county groups would see no row, so the second is never joined."""
    code, sent = _join(tmp_path, "prod", "harju", held=("other_counties_readers_gh",))
    assert (code != 0, sent) == (True, []), sent
    assert "ERR_ACCESS_JOIN_BOTH_COUNTIES" in _said(capsys)


def test_a_reader_joins_the_schema_grant_group_and_one_county_group(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.293: the reader group holds USE SCHEMA and SELECT, so it is joined with the county."""
    code, sent = _join(tmp_path, "prod", "harju")
    assert code == 0, sent
    assert [call[2] for call in sent] == [f"{GROUPS_ENDPOINT}/10", f"{GROUPS_ENDPOINT}/11"], sent
    capsys.readouterr()
    missing = DECLARED.replace("group5_readers_gh\n", "group5_readers_gone\n")
    code, sent = _join(tmp_path, "prod", "harju", declared=missing)
    assert (code != 0, sent) == (True, []), sent
    assert "ERR_ACCESS_JOIN_READER_MISSING" in _said(capsys)
