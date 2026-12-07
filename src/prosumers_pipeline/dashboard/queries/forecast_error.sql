-- Forecast error by county and product (D.3, BI-001): report_published only, columns named.
SELECT
  local_date,
  county_name,
  product_type_name,
  error_kwh,
  row_status,
  publication_id AS batch_id,
  origin_model_version AS model_version
FROM report_published
WHERE local_date <= :date
  AND (county_name = :county OR :county IS NULL)
