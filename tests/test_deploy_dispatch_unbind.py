# tests/test_deploy_dispatch_unbind.py
"""F.228: deploy:dispatch carries the keys to unbind as deploy.yml's unbind input."""

from __future__ import annotations

from deploy_dispatch import _carrying, _dispatch, _dispatch_with


def test_keys_to_unbind_ride_the_dispatch() -> None:
    """F.228: each key goes in one unbind input, space-separated, after the dispatch itself."""
    sent = _dispatch_with(("schemas.prosumers", "volumes.prosumers_raw"))
    assert sent[: len(_dispatch())] == _dispatch(), sent
    assert sent[len(_dispatch()) :] == [
        "-f",
        "inputs[unbind]=schemas.prosumers volumes.prosumers_raw",
    ], sent


def test_no_keys_dispatch_as_before() -> None:
    """F.228: a dispatch with nothing to unbind sends no unbind input at all."""
    assert _dispatch_with(()) == _dispatch()


def test_only_the_dispatch_carries_the_keys() -> None:
    """F.228: main's gh adds the unbind input to the dispatch call, and leaves every read alone."""
    calls: list[list[str]] = []

    def gh(args: list[str]) -> tuple[int, str]:
        calls.append(args)
        return 0, ""

    carried = _carrying(gh, ("schemas.prosumers",))
    carried(["api", "repos/{owner}/{repo}/commits/main"])
    carried(_dispatch())
    assert calls == [
        ["api", "repos/{owner}/{repo}/commits/main"],
        _dispatch_with(("schemas.prosumers",)),
    ], calls
