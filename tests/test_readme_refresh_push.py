# tests/test_readme_refresh_push.py
"""F.180: the README refresh pushes and dispatches the commit it made, keeping its checkout."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "readme-refresh.yml"
STEP = "- name: open the README pull request and dispatch its gate"


def _publish_step() -> list[str]:
    """The stripped, non-blank lines of the step that commits, pushes and dispatches."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert text.count(STEP) == 1, WORKFLOW
    lines: list[str] = []
    for raw in text.split(STEP, 1)[1].splitlines():
        line = raw.strip()
        if line.startswith("- name:"):
            break
        if line:
            lines.append(line)
    return lines


def test_the_refresh_pushes_the_sha_it_committed() -> None:
    """The sha is captured after git commit, and exactly that sha is pushed and dispatched."""
    lines = _publish_step()
    commit = next(i for i, line in enumerate(lines) if line.startswith("commit --message"))
    assert 'committed="$(git rev-parse HEAD)"' in lines, lines
    assert lines.index('committed="$(git rev-parse HEAD)"') > commit, lines
    pushes = [
        line for line in lines if line.startswith("git push origin") and "--delete" not in line
    ]
    assert pushes == ['git push origin "$committed:refs/heads/$BRANCH"'], pushes
    dispatches = [line for line in lines if line.startswith("gh workflow run")]
    assert dispatches == ['gh workflow run ci.yml --ref develop -f head="$committed"'], dispatches


def test_a_superseded_readme_pull_request_is_closed_keeping_the_checkout() -> None:
    """gh pr close --delete-branch deletes the local branch and moves the checkout; never use it."""
    closes = [line for line in _publish_step() if line.startswith("gh pr close")]
    assert closes == ['gh pr close "$number"'], closes
