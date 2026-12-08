# tests/test_gate_command_names.py
"""F.167: every gate's command-outcome envelope names a command a person can run.

The pair is judged, never re-implemented here: the observation is gate-command-names/v1, and
runs.gate_command_names alone decides; these proofs only show the pair bites.
"""

from __future__ import annotations

import spine
from gate_command_names import (
    ENTRYPOINT,
    POLICY,
    ROOT,
    SUBJECT,
    GateCommandNames,
    NamedCommand,
    observe,
)


def test_every_gate_envelope_names_a_declared_task() -> None:
    """Every COMMAND under scripts/ is a declared mise task, as the policy judges it."""
    observed = observe(ROOT)
    assert observed.named, "no envelope command was observed under scripts/"
    assert observed.declared, "no mise task was observed in mise.toml"
    found = spine.evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    assert spine.decide(found).action == "proceed", spine.reasons(found)


def test_an_undeclared_envelope_command_is_refused_by_name() -> None:
    """A command mise.toml does not declare is refused, naming the module that announces it."""
    probe = GateCommandNames(
        named=(NamedCommand(path="scripts/probe.py", command="probe:absent"),),
        declared=("probe:present",),
    )
    found = spine.evaluate(probe, SUBJECT, POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_GATE_COMMAND_UNDECLARED" in codes, found
    assert "scripts/probe.py" in spine.reasons(found), found
