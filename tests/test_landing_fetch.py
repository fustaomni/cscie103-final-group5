# tests/test_landing_fetch.py
"""landing:fetch: declared source files land in raw/landing/<source>/ once each matches (F.192).

These proofs replace the Kaggle download, the landing resolver, the token and the volume with
scripts of their answers, so nothing here reaches Kaggle or Databricks; the last reads
deploy.yml itself.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import spine
from bounded import BoundedResult, Exited
from landing_fetch import (
    ENTRYPOINT,
    POLICY,
    SIX,
    FetchOutcome,
    FetchRequest,
    competition,
    download_command,
    main,
    outcome,
)

REPO = Path(__file__).resolve().parent.parent
LANDING = "dbfs:/Volumes/c/s/raw/landing"
SLUG = "predict-energy-behavior-of-prosumers"
SOURCE = f"https://www.kaggle.com/competitions/{SLUG}/data"
FILES = {"train.csv": b"a,b\n1,2\n", "client.csv": b"c,d\n3,4\n"}
TRAIN = f"{LANDING}/train/train.csv"
CLIENT = f"{LANDING}/client/client.csv"
DOWNLOADED = FetchOutcome(ended="kind=exited code=0", exit_code=0, said="")


class FakeFetch:
    """The download as landing:fetch calls it: the competition asked for, the files left."""

    def __init__(self, files: dict[str, bytes], answer: FetchOutcome = DOWNLOADED) -> None:
        self.files = files
        self.answer = answer
        self.asked: list[str] = []

    def __call__(self, slug: str, into: Path) -> FetchOutcome:
        self.asked.append(slug)
        for name, data in self.files.items():
            (into / name).write_bytes(data)
        return self.answer


class FakeVolume:
    """The raw volume as land uses it: sizes already there, folders made, files copied."""

    def __init__(self, sizes: dict[str, int] | None = None) -> None:
        self.sizes = dict(sizes or {})
        self.made: list[str] = []
        self.copied: list[str] = []

    def size(self, path: str) -> int | None:
        return self.sizes.get(path)

    def mkdir(self, path: str) -> None:
        self.made.append(path)

    def copy(self, local: Path, remote: str) -> None:
        self.copied.append(remote)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _root(tmp_path: Path) -> Path:
    """A checkout whose source manifest declares the two files above."""
    root = tmp_path / "checkout"
    (root / "contracts").mkdir(parents=True)
    blocks = [
        f'[[files]]\nname = "{name}"\nsize_bytes = {len(data)}\nsha256 = "{_sha(data)}"\n'
        for name, data in FILES.items()
    ]
    head = f'contract = "source-manifest/v1"\nsource = "{SOURCE}"\n\n'
    manifest = root / "contracts" / "source-manifest.toml"
    manifest.write_text(head + "\n".join(blocks), encoding="utf-8")
    return root


def _run(tmp_path: Path, fetch: FakeFetch, volume: FakeVolume, *, allowed: bool = True) -> int:
    return main(
        ["prod"],
        root=_root(tmp_path),
        resolve=lambda _target: LANDING,
        credentials=lambda: allowed,
        fetch=fetch,
        volume=volume,
    )


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_declared_files_land_in_each_sources_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every declared file whose bytes match lands in raw/landing/<source>/<file>."""
    fetch, volume = FakeFetch(FILES), FakeVolume()
    assert _run(tmp_path, fetch, volume) == 0
    printed = _printed(capsys)
    assert printed["code"] == "landed", printed
    assert fetch.asked == [SLUG], fetch.asked
    assert volume.copied == [TRAIN, CLIENT], volume.copied


def test_a_file_whose_bytes_differ_lands_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Bytes of the declared size but another digest refuse the run, and nothing lands."""
    fetch, volume = FakeFetch({**FILES, "train.csv": b"a,b\n1,3\n"}), FakeVolume()
    assert _run(tmp_path, fetch, volume) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_LANDING_FETCH_FILE_MISMATCH" in message, message
    assert volume.copied == [], volume.copied


def test_a_declared_file_missing_lands_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A declared file the download did not leave refuses the run, and nothing lands."""
    fetch, volume = FakeFetch({"train.csv": FILES["train.csv"]}), FakeVolume()
    assert _run(tmp_path, fetch, volume) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_LANDING_FETCH_FILE_MISSING" in message, message
    assert volume.copied == [], volume.copied


def test_a_failed_download_is_named_with_kaggles_own_words(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.208: a Kaggle CLI that failed is named with how it ended and what it said."""
    refused = FetchOutcome(ended="kind=exited code=1", exit_code=1, said="403 - Forbidden")
    fetch, volume = FakeFetch({}, refused), FakeVolume()
    assert _run(tmp_path, fetch, volume) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_LANDING_FETCH_DOWNLOAD_FAILED" in message, message
    assert "403 - Forbidden" in message, message
    assert volume.copied == [], volume.copied


def test_the_cli_outcome_keeps_its_exit_and_last_words() -> None:
    """F.208: a non-zero exit is a failure, and what the CLI printed travels with it."""
    failed = BoundedResult(
        argv=("kaggle",),
        termination=Exited(code=1),
        stdout="",
        stderr="403 - Forbidden\n",
        duration_seconds=0.1,
    )
    read = outcome(failed)
    assert read.exit_code == 1, read
    assert "403 - Forbidden" in read.said and "code=1" in read.ended, read
    clean = failed.model_copy(update={"termination": Exited(code=0), "stderr": ""})
    assert outcome(clean).exit_code == 0


def test_the_cli_runs_with_the_six_it_imports_but_does_not_declare(tmp_path: Path) -> None:
    """F.209: the pinned Kaggle CLI starts only beside six, which it imports undeclared."""
    command = download_command(SLUG, tmp_path)
    assert command[command.index("--with") + 1] == SIX, command
    assert command.index("--with") < command.index("kaggle"), command


def test_a_missing_token_refuses_before_any_download(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without KAGGLE_API_TOKEN nothing is downloaded and the refusal names the token."""
    fetch, volume = FakeFetch(FILES), FakeVolume()
    assert _run(tmp_path, fetch, volume, allowed=False) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_LANDING_FETCH_CREDENTIALS_MISSING" in message, message
    assert fetch.asked == [], fetch.asked


def test_a_file_already_landed_is_not_copied_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file already in its folder at its declared size is kept, so a rerun lands nothing new."""
    fetch, volume = FakeFetch(FILES), FakeVolume({TRAIN: len(FILES["train.csv"])})
    assert _run(tmp_path, fetch, volume) == 0
    assert _printed(capsys)["code"] == "landed"
    assert volume.copied == [CLIENT], volume.copied


def test_only_an_exact_kaggle_host_names_a_competition() -> None:
    """F.199: kaggle.com and www.kaggle.com name a competition; look-alike hosts name none."""
    assert competition("https://www.kaggle.com/competitions/x/data") == "x"
    assert competition("https://kaggle.com/competitions/x/data") == "x"
    assert competition("https://evilkaggle.com/competitions/x/data") is None
    assert competition("https://kaggle.com.evil.test/competitions/x/data") is None


def test_the_competition_is_read_from_the_manifest_source() -> None:
    """Only a Kaggle competition URL names a competition to download."""
    assert competition(SOURCE) == SLUG
    assert competition("https://example.com/competitions/x/data") is None


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = FetchRequest(
        target="prod",
        manifest_read=True,
        competition=SLUG,
        landing=LANDING,
        credentials=True,
        files=(),
    )
    found = spine.evaluate(request, "not_landing_fetch", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_LANDING_FETCH_INPUT_MISSING" in codes, found


def test_the_deploy_workflow_lands_the_sources_before_running_a_job() -> None:
    """deploy.yml lands the declared sources right before it runs a named job on prod."""
    text = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    fetch = 'if [ -n "$JOB" ]; then mise run run landing:fetch prod; fi'
    # F.232: the run may carry an injected point after prod; the order is what this proves.
    job = 'if [ -n "$JOB" ]; then mise run run bundle:run "$JOB" prod'
    assert fetch in text and text.index(fetch) < text.index(job), text
    assert "KAGGLE_API_TOKEN: ${{ secrets.KAGGLE_API_TOKEN }}" in text, text
