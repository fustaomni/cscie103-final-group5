# tests/test_freeze_bot.py
"""F.187: the bot that opens the README pull request may author a change while the freeze holds.

The README refresh opens its pull request as the fustaomni-cscie103-bot GitHub App, so the
freeze must name that App's bot in both author forms, or runs.freeze_author refuses every
README pull request the App opens.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP = "fustaomni-cscie103-bot"


def test_the_readme_bot_app_may_author_during_the_freeze() -> None:
    """The freeze names the README App's bot as login[bot] and as app/<slug>."""
    freeze = tomllib.loads((REPO / "contracts" / "freeze.toml").read_text(encoding="utf-8"))
    bots = freeze["bots"]
    assert f"{APP}[bot]" in bots, bots
    assert f"app/{APP}" in bots, bots
