# tests/test_machine_trust_usage.py
"""machine:trust's declared interface hands every digest to its script (D.478).

D.477 let machine_trust.py take a digest per edited config, but the task's usage spec in
mise.toml still declared one optional digest, so mise refused a second before the script
ran, and D.477's proofs, calling main() directly, never crossed that layer. This runs the
task's own lines through real mise in a scratch project, trusted by MISE_TRUSTED_CONFIG_PATHS
as tests/test_generated_gate.py does, with a stub script that prints what it received.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HEADER = '[tasks."machine:trust"]'
STUB = "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"


def _declared() -> str:
    """The task's own block from mise.toml, verbatim, from its header to the blank line."""
    lines = (REPO / "mise.toml").read_text(encoding="utf-8").splitlines()
    start = lines.index(HEADER)
    return "\n".join(lines[start : lines.index("", start)]) + "\n"


def _received(base: Path, *words: str) -> list[str]:
    """Run the declared task through mise with these words; return what the script got."""
    project = base / "project"
    (project / "scripts").mkdir(parents=True)
    (project / "mise.toml").write_text(_declared(), encoding="utf-8")
    (project / "scripts" / "machine_trust.py").write_text(STUB, encoding="utf-8")
    environment = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    environment["MISE_TRUSTED_CONFIG_PATHS"] = str(project.resolve())
    done = subprocess.run(
        ["mise", "run", "machine:trust", *words],
        cwd=project,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    printed = [line for line in done.stdout.splitlines() if line.startswith("[")]
    assert printed, done.stdout + done.stderr
    received = json.loads(printed[-1])
    assert isinstance(received, list), received
    return [str(word) for word in received]


def test_the_declared_task_hands_every_digest_to_the_script(tmp_path: Path) -> None:
    """D.478: no digest, or two, reach machine_trust.py as separate arguments."""
    checkout = str(tmp_path / "checkout")
    first, second = "a" * 64, "b" * 64
    assert _received(tmp_path / "none", checkout) == [checkout]
    assert _received(tmp_path / "two", checkout, first, second) == [checkout, first, second]
