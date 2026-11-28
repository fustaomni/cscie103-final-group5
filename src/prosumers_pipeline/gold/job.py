# src/prosumers_pipeline/gold/job.py
"""The daily job's gold task (A.14): the entry point the wheel's metadata names.

The layer's work lands with B.8. Until then the task fails loudly, rather than
reporting a run that did nothing.
"""


def main() -> None:
    """Run the gold layer of the daily job."""
    raise NotImplementedError("the gold task's work lands with B.8")
