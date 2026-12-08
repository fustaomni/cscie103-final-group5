# scripts/ci_secret.py
"""auth:rotate-ci-secret: CI's Databricks secret rotated on the spine, and never shown (D.90).

THE SHELL TASK IT REPLACES parsed with python -c json.load, found the principal by a display
name written as a literal, and piped the new secret through a pipeline any failure could print.
Here the principal is found by the declared client id and judged by runs.ci_secret before
anything is created; every answer is read into a model; the secret is held as a SecretStr and
handed to gh secret set on stdin; and a malformed answer is reported by field location only.
The house runner databricks_cli.cli renders the whole validation error, input included, so it
never reads an answer that may carry a secret. The old secret is not revoked: revoking first
would break every run between the rotation and the next successful deploy.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import BaseModel, SecretStr, ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import ScimList
from library_errors import ToolFailedError, ToolOutputUnreadableError
from project_identity import load as load_identity
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "ci_secret"
ENTRYPOINT = "data.runs.ci_secret.deny"
SUBJECT = "ci_secret"
COMMAND = "auth:rotate-ci-secret"
# THE NAME OF THE GITHUB SECRET THE VALUE IS STORED AS, never a value: named for the slot, so
# ruff's S105, which matches credential words in a name, stays on guard for a real one.
STORED_AS = "DATABRICKS_CLIENT_SECRET"
PRINCIPALS = "/api/2.0/account/scim/v2/ServicePrincipals"
LIFETIME = '{"lifetime":"7776000s"}'
REMEDIATION = "check databricks auth for the account profile, then rerun"

Api = Callable[[Sequence[str]], str | None]
Store = Callable[[str, str], bool]


class _Created(Reading):
    id: str
    secret: SecretStr
    expire_time: str


class RotationRequest(Contract):
    """What the rotation observed before creating anything: facts only (D.90)."""

    client_id: str
    matching: tuple[str, ...]


def _api(args: Sequence[str]) -> str | None:
    """databricks's answer, or None when it gave none."""
    done = subprocess.run(["databricks", *args], capture_output=True, text=True, check=False)
    return done.stdout if done.returncode == 0 else None


def _store(name: str, value: str) -> bool:
    """gh secret set with the value on stdin: never an argument, never echoed."""
    done = subprocess.run(
        ["gh", "secret", "set", name], input=value, capture_output=True, text=True, check=False
    )
    return done.returncode == 0


def _read[M: BaseModel](model: type[M], answer: str | None, what: str) -> M:
    """An answer read into its model; a mismatch names field locations, never their values."""
    if answer is None:
        raise ToolFailedError(
            f"databricks could not {what}", remediation=REMEDIATION, tool="databricks"
        )
    try:
        return model.model_validate_json(answer)
    except ValidationError as error:
        locations = (entry["loc"] for entry in error.errors(include_input=False))
        where = ", ".join(".".join(str(part) for part in loc) for loc in locations)
        raise ToolOutputUnreadableError(
            f"databricks answered {what} in another shape at: {where}",
            remediation=REMEDIATION,
            tool="databricks",
        ) from None


def _halt(failed: ToolFailedError | ToolOutputUnreadableError) -> int:
    """Nothing is reported rotated that was not stored; no message ever holds the secret."""
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
    detail = {"decision": stopped.model_dump(mode="json"), "error": failed.as_dict()}
    return enforce(announce(COMMAND, stopped, "rotation_halted", failed.message, detail))


def main(*, root: Path = ROOT, api: Api = _api, store: Store = _store) -> int:
    """Find CI's principal by its declared client id, judge it, rotate, and store on stdin."""
    client_id = load_identity(root).ci_client_id
    try:
        listing = _read(ScimList, api(["api", "get", PRINCIPALS]), "list service principals")
    except (ToolFailedError, ToolOutputUnreadableError) as failed:
        return _halt(failed)
    request = RotationRequest(
        client_id=client_id,
        matching=tuple(r.id or "" for r in listing.resources if r.application_id == client_id),
    )
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    observed = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "rotation_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    endpoint = f"/api/2.0/accounts/servicePrincipals/{request.matching[0]}/credentials/secrets"
    try:
        answer = api(["api", "post", endpoint, "--json", LIFETIME])
        created = _read(_Created, answer, "create a secret")
    except (ToolFailedError, ToolOutputUnreadableError) as failed:
        return _halt(failed)
    if not store(STORED_AS, created.secret.get_secret_value()):
        unstored = ToolFailedError(
            f"gh could not set {STORED_AS}", remediation="check gh auth status", tool="gh"
        )
        return _halt(unstored)
    data = {
        **observed,
        "secret_id": created.id,
        "expire_time": created.expire_time,
        "decision": decision.model_dump(mode="json"),
    }
    message = f"{STORED_AS} rotated: secret {created.id}, expiring {created.expire_time}"
    return enforce(announce(COMMAND, decision, "secret_rotated", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
