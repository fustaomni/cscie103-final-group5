-- Which publication and model the dashboard shows (D.3, BI-001): report_published only.
SELECT
  local_date,
  county_name,
  published_at,
  reporting_cutoff,
  as_of_date,
  publication_id AS batch_id,
  origin_model_version AS model_version
FROM report_published
WHERE local_date <= :date
  AND (county_name = :county OR :county IS NULL)
