# src/prosumers_pipeline/scoring/job.py
"""The daily job's scoring task (A.14): the entry point the wheel's metadata names.

The layer's work lands with E.6. Until then the task fails loudly, rather than
reporting a run that did nothing.
"""


def main() -> None:
    """Run the scoring layer of the daily job."""
    raise NotImplementedError("the scoring task's work lands with E.6")
