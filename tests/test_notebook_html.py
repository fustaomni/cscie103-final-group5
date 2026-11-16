# tests/test_notebook_html.py
"""notebook:html converts a notebook's saved outputs to one HTML file, executing nothing (D.481).

A notebook with one saved stream output is written here and converted by the real task through
mise; the HTML must carry that output, which only a conversion of the saved outputs can produce.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAID = "printed by the cell and kept in the notebook"


def _notebook(path: Path) -> Path:
    cell = {
        "cell_type": "code",
        "execution_count": 1,
        "metadata": {},
        "source": "print('never run here')",
        "outputs": [{"output_type": "stream", "name": "stdout", "text": SAID + "\n"}],
    }
    kernel = {"name": "python3", "display_name": "Python 3", "language": "python"}
    document = {
        "cells": [cell],
        "metadata": {"kernelspec": kernel},
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_a_notebook_is_converted_to_html_with_its_saved_outputs(tmp_path: Path) -> None:
    """D.481: the saved output reaches the HTML, and nothing is executed to produce it."""
    notebook = _notebook(tmp_path / "saved.ipynb")
    out = tmp_path / "out"
    environment = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    done = subprocess.run(
        ["mise", "run", "notebook:html", str(notebook), str(out)],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    html = (out / "saved.html").read_text(encoding="utf-8")
    assert SAID in html, html[:500]
    assert "never run here" in html and "\\nnever run here\\n" not in html, html[:500]


PIXEL = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
DESCRIBED = "a bar chart of ratings per star"


def test_a_figure_keeps_its_alternative_text_and_ipython_is_highlighted(tmp_path: Path) -> None:
    """D.482: the image's alt text reaches the HTML, and neither fallback is logged."""
    figure = {
        "output_type": "display_data",
        "data": {"image/png": PIXEL, "text/plain": "<Figure>"},
        "metadata": {"image/png": {"alt": DESCRIBED}},
    }
    cell = {
        "cell_type": "code",
        "execution_count": 1,
        "metadata": {},
        "source": "show()",
        "outputs": [figure],
    }
    language = {"name": "python", "pygments_lexer": "ipython3"}
    kernel = {"name": "python3", "display_name": "Python 3", "language": "python"}
    document = {
        "cells": [cell],
        "metadata": {"kernelspec": kernel, "language_info": language},
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    notebook = tmp_path / "figure.ipynb"
    notebook.write_text(json.dumps(document), encoding="utf-8")
    out = tmp_path / "out"
    environment = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    done = subprocess.run(
        ["mise", "run", "notebook:html", str(notebook), str(out)],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    html = (out / "figure.html").read_text(encoding="utf-8")
    assert f'alt="{DESCRIBED}"' in html, html[:500]
    logged = done.stdout + done.stderr
    assert "Alternative text is missing" not in logged, logged
    assert "lexer unavailable" not in logged, logged
