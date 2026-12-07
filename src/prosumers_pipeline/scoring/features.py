# src/prosumers_pipeline/scoring/features.py
"""The daily DAG's features stage (F.2): the entry point the wheel's metadata names."""

# The table the features task writes and the score task reads (contracts/job-dag.toml).
FEATURES = "features"


def main() -> None:
    """Run the features stage of the daily job."""
    raise NotImplementedError("declared by F.2; built by its own step")
