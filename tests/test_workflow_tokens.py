# tests/test_workflow_tokens.py
"""F.187: workflows:tokens refuses a pull request opened or updated with GITHUB_TOKEN.

Nothing is faked: each proof writes a workflow under a temporary .github/workflows, and the
real runs.workflow_tokens policy judges it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import workflow_tokens

REPO = Path(__file__).resolve().parent.parent
PINNED = "actions/create-github-app-token@1b10c78c7865c340bc4f6099eb2f838309f1e8c3"

OPENED_BY_ACTIONS_BOT = """on: push
jobs:
  refresh:
    runs-on: ubuntu-latest
    steps:
      - name: open the pull request
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh pr create --base develop --head feature/x
"""

OPENED_BY_APP_INSTALLATION = """on: push
jobs:
  refresh:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/create-github-app-token@1b10c78c7865c340bc4f6099eb2f838309f1e8c3
        id: app-token
        with:
          client-id: ${{ vars.BOT_APP_CLIENT_ID }}
          private-key: ${{ secrets.BOT_APP_PRIVATE_KEY }}
      - name: open the pull request
        env:
          GH_TOKEN: ${{ steps.app-token.outputs.token }}
        run: gh pr create --base develop --head feature/x
"""


def _root(tmp_path: Path, workflow: str) -> Path:
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "refresh.yml").write_text(workflow, encoding="utf-8")
    return tmp_path


def test_a_pull_request_opened_with_github_token_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """gh pr create run with GITHUB_TOKEN is refused, naming the workflow, job and step."""
    code = workflow_tokens.main([], root=_root(tmp_path, OPENED_BY_ACTIONS_BOT))
    out = capsys.readouterr().out
    assert code != 0, out
    said = "refresh.yml job refresh step 1 opens or updates a pull request with GITHUB_TOKEN"
    assert said in out, out


def test_a_pull_request_opened_with_an_app_token_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same step run with a GitHub App installation token passes, and is still read."""
    code = workflow_tokens.main([], root=_root(tmp_path, OPENED_BY_APP_INSTALLATION))
    out = capsys.readouterr().out
    assert code == 0, out
    assert "1 pull request step(s), none with GITHUB_TOKEN" in out, out


def test_the_readme_refresh_mints_an_app_token(capsys: pytest.CaptureFixture[str]) -> None:
    """The committed README refresh opens its pull request with the bot App's token, never ours."""
    text = (REPO / ".github" / "workflows" / "readme-refresh.yml").read_text(encoding="utf-8")
    assert PINNED in text, text
    assert "GH_TOKEN: ${{ steps.app-token.outputs.token }}" in text, text
    assert "permission-contents: write" in text, text
    assert "permission-pull-requests: write" in text, text
    code = workflow_tokens.main([], root=REPO)
    out = capsys.readouterr().out
    assert code == 0, out
