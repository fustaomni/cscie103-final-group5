# tests/test_command_codes.py
"""Every command declares the outcome codes it emits, and emits no other (D.220).

The problem registry holds policy codes; command codes are its second namespace. An
envelope whose code its command never declared is refused where it is built.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from command_outcome import CommandOutcome


def test_an_undeclared_command_code_is_refused() -> None:
    """D.220: commit declares the codes it emits, and this one is not among them."""
    with pytest.raises(ValidationError, match="undeclared"):
        CommandOutcome.model_validate(
            {
                "command": "commit",
                "outcome": "success",
                "code": "never_declared_anywhere",
                "message": "a code no declaration names",
                "data": {},
            }
        )
