# src/prosumers_pipeline/silver/job.py
"""The daily job's silver task (A.14): the entry point the wheel's metadata names.

The layer's work lands with B.5. Until then the task fails loudly, rather than
reporting a run that did nothing.
"""


def main() -> None:
    """Run the silver layer of the daily job."""
    raise NotImplementedError("the silver task's work lands with B.5")
