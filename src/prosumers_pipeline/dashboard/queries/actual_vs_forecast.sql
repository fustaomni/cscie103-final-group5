-- Actual against forecast energy per day (D.3, BI-001): report_published only, columns named.
SELECT
  local_date,
  county_name,
  product_type_name,
  actual_kwh,
  forecast_kwh,
  publication_id AS batch_id,
  origin_model_version AS model_version
FROM report_published
WHERE local_date <= :date
  AND (county_name = :county OR :county IS NULL)
