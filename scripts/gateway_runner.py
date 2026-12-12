# scripts/gateway_runner.py
"""The gateway's runner: start the task, stream it live, and return what it did (D.143, D.20).

It decides nothing and records nothing: the evaluator decided before it starts, and the
recorder seals what it returns. The one Popen D.146 bounds is here.
"""

from __future__ import annotations

import codecs
import errno
import fcntl
import hashlib
import os
import pty
import struct
import subprocess
import sys
import termios
import time
from collections.abc import Sequence
from typing import ClassVar, Literal, overload

from pydantic import Field, NonNegativeFloat, NonNegativeInt

from contract_base import Contract
from one_trace import child_environment
from pr_logs import ANSI

TAIL = 40


class TaskRun(Contract):
    """task-run/v1: one task run through the wrapper."""

    CONTRACT_ID: ClassVar[str] = "task-run/v1"

    contract: Literal["task-run/v1"] = "task-run/v1"
    task: str = Field(min_length=1)
    arguments: tuple[str, ...]
    exit_code: int
    duration_seconds: NonNegativeFloat
    output_lines: NonNegativeInt
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tail: tuple[str, ...]


RAW = "--raw"


def _raw(launcher: Sequence[str]) -> list[str]:
    """Ask mise for raw streams, so it hands the task the terminal instead of reading by line."""
    head = list(launcher)
    return [*head, RAW] if head and head[-1] == "run" else head


def _sized(secondary: int) -> None:
    """Give the pseudo-terminal the gateway's window size, not the zero by zero a new one has."""
    try:
        columns, rows = os.get_terminal_size(sys.stdout.fileno())
    except (OSError, ValueError):
        return
    fcntl.ioctl(secondary, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


def _read(primary: int) -> bytes:
    """Read what the terminal shows; a terminal whose task has gone reads as the end (EIO)."""
    try:
        return os.read(primary, 4096)
    except OSError as error:
        if error.errno == errno.EIO:
            return b""
        raise


@overload
def _start(
    argv: list[str], run_id: str, stream: int, *, text: Literal[True]
) -> subprocess.Popen[str]: ...


@overload
def _start(
    argv: list[str], run_id: str, stream: int, *, text: Literal[False]
) -> subprocess.Popen[bytes]: ...


def _start(
    argv: list[str], run_id: str, stream: int, *, text: bool
) -> subprocess.Popen[str] | subprocess.Popen[bytes]:
    """The one Popen D.146 bounds, carrying the trace every child inherits (D.190).

    stderr joins stdout: on a terminal both are the terminal, through a pipe one stream.
    """
    return subprocess.Popen(
        argv,
        stdout=stream,
        stderr=subprocess.STDOUT,
        text=text,
        bufsize=1 if text else -1,
        # PYTHON CHILDREN WRITE EACH LINE AS THEY PRINT IT: into a pipe Python
        # block-buffers stdout, so a task's own lines arrived after a child's (D.20).
        env={**child_environment(os.environ, run_id), "PYTHONUNBUFFERED": "1"},
    )


def _on_a_terminal(
    task: str, arguments: tuple[str, ...], launcher: Sequence[str], run_id: str
) -> TaskRun:
    """Run the task on a pseudo-terminal and copy what it shows to the console (D.682).

    Stdin stays inherited, so a prompt reaches the person. The record digests the bytes the
    terminal showed, carriage returns included, and the tail drops them.
    """
    began = time.monotonic()
    hashed = hashlib.sha256()
    shown = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    primary, secondary = pty.openpty()
    try:
        _sized(secondary)
        child = _start([*_raw(launcher), task, *arguments], run_id, secondary, text=False)
    except BaseException:
        os.close(primary)
        raise
    finally:
        os.close(secondary)
    try:
        with child:
            while chunk := _read(primary):
                hashed.update(chunk)
                shown.extend(chunk)
                sys.stdout.write(decoder.decode(chunk))
                sys.stdout.flush()
            finished = child.wait()
    finally:
        os.close(primary)
    lines = shown.decode("utf-8", "replace").split("\n")
    if lines[-1] == "":
        lines.pop()
    return TaskRun.model_validate(
        {
            "task": task,
            "arguments": arguments,
            "exit_code": finished,
            "duration_seconds": round(time.monotonic() - began, 3),
            "output_lines": len(lines),
            "output_sha256": hashed.hexdigest(),
            "tail": tuple(ANSI.sub("", line.rstrip("\r")) for line in lines[-TAIL:]),
        }
    )


def launch(task: str, arguments: tuple[str, ...], launcher: Sequence[str], run_id: str) -> TaskRun:
    """Start the task, write its output to the console as it arrives, and return its run."""
    if sys.stdout.isatty() and sys.stderr.isatty():
        return _on_a_terminal(task, arguments, launcher, run_id)
    started = time.monotonic()
    digest = hashlib.sha256()
    tail: list[str] = []
    count = 0
    with _start([*launcher, task, *arguments], run_id, subprocess.PIPE, text=True) as process:
        if process.stdout is None:
            raise OSError("the task's output could not be captured")
        for line in process.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            digest.update(line.encode("utf-8"))
            count += 1
            tail.append(ANSI.sub("", line.rstrip("\n")))
            if len(tail) > TAIL:
                del tail[0]
        exit_code = process.wait()
    return TaskRun(
        task=task,
        arguments=arguments,
        exit_code=exit_code,
        duration_seconds=round(time.monotonic() - started, 3),
        output_lines=count,
        output_sha256=digest.hexdigest(),
        tail=tuple(tail),
    )
