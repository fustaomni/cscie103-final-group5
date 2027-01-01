# Prosumers energy lakehouse

<!-- Rendered by scripts/readme_render.py from contracts/team.toml, contracts/timeline.toml and contracts/deck.toml. -->

Dataset: Enefit: Predict Energy Behavior of Prosumers (Kaggle, CC BY-NC-SA 4.0)

## Team

| Role | Owns | Backup |
|---|---|---|
| data-engineer-platform | Platform, orchestration, robustness and release | data-engineer-ingestion |
| data-engineer-ingestion | Ingestion and data layers | data-engineer-platform |
| data-architect | Data architecture | bi-analyst |
| bi-analyst | BI, dashboard and security | data-architect |
| data-scientist-model | Modeling and MLflow | data-scientist-scoring |
| data-scientist-scoring | Scoring and evaluation | data-scientist-model |

## Delivery timeline

| Due | Deliverable | Plan step |
|---|---|---|
| 2026-11-30 | Integration gate for the scheduled run | F.14 |
| 2026-12-01 | Pipeline identities rebuilt from an empty namespace | F.12 |
| 2026-12-08 | Live presentation | G.9 |

## Final deck

20 slides, presented 2026-12-08 (G.3, G.9).

## Plan status

Observed on origin/develop at 060d15f49045, 2027-01-01T05:42:54.858128+00:00.

- done: 531

## Rules the repository enforces

| Rules | Contract | Policy | Enforcement point | Proof |
|---|---|---|---|---|
| The commit messages are observed, never assumed; Every trailer key is declared; No trailer carries a link; History a merge brings in carries no refused trailer | commit_message.CommitMessages | runs.commit_message | task commit:message, gate declared trailers | tests/test_trailers.py |
| The push request is supplied, never assumed; A detached head is never pushed; A protected branch changes only through a merged pull request; The full gate passed at the commit being pushed | branch_push.PushRequest | runs.branch_push | task branch:push | tests/test_branch_push.py |
| The merge request is supplied, never assumed; Exactly one positive pull request number is given; The pull request targets develop; The pull request reads as merged once the merge is done | pr_merge.PrMergeRequest | runs.pr_merge | task pr:merge | tests/test_pr_merge.py |
| The ref updates must be observed; Every ref update is a fast-forward; Every ref update's ancestry is known | push_lineage.PushUpdates | runs.push_lineage | task hook:fast-forward | tests/test_pre_push_lineage.py |
| The branch and tag updates must be observed; A branch or tag moves only forward; A deleted branch or tag leaves its commits held by another ref; Every branch and tag update's lineage is known; No rebase is ever started | ref_lineage.RefTransaction | runs.ref_lineage | task hook:ref-lineage | tests/test_ref_lineage.py |
| A weakened test is declared in contracts/test-exceptions.toml; A test exception is honoured only until it expires; A test exception a range relies on lasts past today, UTC; A range is judged with the policy at its base | weakening.RangeWeakening | runs.test_weakening | gate test weakening | tests/test_test_weakening_gate.py |
