# tests/test_staging_weakening_base.py
"""Every target deploy.yml offers has a test-weakening base (F.260).

bundle:deploy judges the weakenings a deploy carries since its target's release base. A target
with no base refuses before anything deploys, as staging's first dispatch did, so each target
deploy.yml offers must name one; staging names the main prod deploys.
"""

from __future__ import annotations

from job_dispatch import _targets
from weakening import RELEASE_BASES


def test_every_target_deploy_yml_offers_has_a_release_base() -> None:
    """Prod and staging both judge a deploy against origin/main, the release they deploy."""
    offered = _targets()
    assert offered == ("prod", "staging"), offered
    bases = {target: RELEASE_BASES.get(target) for target in offered}
    assert bases == {"prod": "origin/main", "staging": "origin/main"}, bases
