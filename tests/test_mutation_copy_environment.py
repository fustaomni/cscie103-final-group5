# tests/test_mutation_copy_environment.py
"""A killer in mutation:check's copy runs on the environment the runtime contract names (A.22).

runtime_contract.enforce() requires sys.prefix to be ROOT/.venv, and every governed entrypoint
calls it through command_outcome.boundary. The copy mutation:check judges killers in holds only
the listed files, so it had no .venv and the contract stopped every such killer. The probe asks
exactly what RuntimeContract.in_the_expected_venv asks, from inside a real killer run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import mutation_check

PROBE = "\n".join(
    (
        "import sys",
        "from pathlib import Path",
        "",
        "",
        "def test_probe() -> None:",
        "    expected = (Path(__file__).parent / '.venv').resolve()",
        "    assert Path(sys.prefix).resolve() == expected, (sys.prefix, expected)",
        "",
    )
)


def test_the_copy_venv_is_this_interpreters_environment(tmp_path: Path) -> None:
    """The copy's .venv resolves to the environment the killers run in, never another."""
    mutation_check._provision(tmp_path)
    assert (tmp_path / ".venv").resolve() == Path(sys.prefix).resolve()


def test_a_killer_in_the_copy_finds_its_interpreter_as_the_copys_venv(tmp_path: Path) -> None:
    """A killer run as mutation:check runs it sees sys.prefix and the copy's .venv agree."""
    (tmp_path / "test_probe.py").write_text(PROBE, encoding="utf-8")
    mutation_check._provision(tmp_path)
    run = mutation_check._run(tmp_path, "test_probe.py")
    assert run.exit_code == 0, run.tail
