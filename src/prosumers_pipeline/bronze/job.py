# src/prosumers_pipeline/bronze/job.py
"""The daily job's bronze task (A.14): the entry point the wheel's metadata names.

The layer's work lands with A.15. Until then the task fails loudly, rather than
reporting a run that did nothing.
"""


def main() -> None:
    """Run the bronze layer of the daily job."""
    raise NotImplementedError("the bronze task's work lands with A.15")
