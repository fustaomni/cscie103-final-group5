# src/prosumers_pipeline/quality/job.py
"""The daily job's quality task (A.14): the entry point the wheel's metadata names.

The layer's work lands with B.7. Until then the task fails loudly, rather than
reporting a run that did nothing.
"""


def main() -> None:
    """Run the quality layer of the daily job."""
    raise NotImplementedError("the quality task's work lands with B.7")
