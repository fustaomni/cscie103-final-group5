-- src/prosumers_pipeline/gold/ddl.sql
-- The gold tables, as declared in contracts/gold-shapes.toml and posted as Group5_Gold_DDL.sql.
-- gold/tables.py reads this file: it runs Part 1 on every run and adds the keys of Part 2
-- that are missing, where the catalog supports them (Unity Catalog).
-- Table names are written bare here; tables.py puts the run's catalog and schema in front.
--
-- No CHECK constraints. Databricks refuses a CHECK on a table that carries a row filter, which
-- report_published and gold_energy_price_hourly do; the other tables carry none by choice.

-- Part 1. Tables

-- One row per county x is_business x product_type x is_consumption x hour.
CREATE TABLE IF NOT EXISTS fact_energy_hourly (
  county INT NOT NULL COMMENT 'County ID.',
  is_business BOOLEAN NOT NULL COMMENT 'true = business, false = household.',
  product_type INT NOT NULL COMMENT 'Contract type code, 0 to 3.',
  is_consumption BOOLEAN NOT NULL COMMENT 'true = consumption, false = production.',
  hour_local TIMESTAMP_NTZ NOT NULL COMMENT 'Hour start as labelled in the source. No time-zone conversion.',
  local_date DATE COMMENT 'Date of hour_local.',
  energy_kwh DOUBLE COMMENT 'Energy in kWh (unit inferred). Additive. NULL where the source target is missing.',
  electricity_price_eur_mwh DOUBLE COMMENT 'Hourly price, EUR/MWh, of this Estonian hour (price file label plus one hour). Never SUM or AVG across segments. NULL where the source has no price.',
  gas_price_low_eur_mwh DOUBLE COMMENT 'Lowest gas price of the day, EUR/MWh. NULL where the source has no price.',
  gas_price_high_eur_mwh DOUBLE COMMENT 'Highest gas price of the day, EUR/MWh. NULL where the source has no price.',
  source_row_count INT COMMENT 'Silver train rows summed into the row. Expected: 1.',
  max_data_block_id INT COMMENT 'Highest data_block_id among those rows, as of the last write of this row.',
  origin_manifest_id STRING COMMENT 'Manifest of the run that last wrote the row.',
  row_hash BIGINT COMMENT 'Hash of the measures. MERGE updates a matched row only when the hashes differ.'
)
USING DELTA
COMMENT 'Actual hourly energy per segment and direction, with hourly electricity and daily gas prices.';

-- One row per county.
CREATE TABLE IF NOT EXISTS dim_county (
  county INT NOT NULL COMMENT 'County ID, 0 to 15.',
  county_name STRING COMMENT 'County name from county_id_to_name_map.json. ID 12 is UNKNOWN.',
  is_harju BOOLEAN COMMENT 'true for the county named HARJUMAA in the county map (county 0 in the Kaggle file).'
)
USING DELTA
COMMENT 'County names for labels and for the Harju flag.';

-- One row per product type.
CREATE TABLE IF NOT EXISTS dim_product_type (
  product_type INT NOT NULL COMMENT 'Code 0 to 3.',
  product_type_name STRING COMMENT '0 Combined, 1 Fixed, 2 General service, 3 Spot. Names from the competition Dataset Description.'
)
USING DELTA
COMMENT 'Contract type names for labels.';

-- One row per local date.
CREATE TABLE IF NOT EXISTS dim_date (
  local_date DATE NOT NULL COMMENT 'One row per date, from the earlier of the first fact date and the first forecast date to the day the latest run forecasts.',
  year INT COMMENT 'Calendar year.',
  month INT COMMENT 'Month, 1 to 12.',
  day_of_week INT COMMENT '1 = Monday to 7 = Sunday. Computed as weekday(local_date) + 1.',
  is_weekend BOOLEAN COMMENT 'true on Saturday and Sunday.',
  hours_in_day INT COMMENT 'Hourly slots on this date: 24 on every date. The profiled train data has 24 distinct hour labels per date.'
)
USING DELTA
COMMENT 'Date attributes for filters.';

-- One row per county x is_business x product_type x is_consumption x hour.
-- Contains every fact row and every forecast row, joined on the five keys (FULL OUTER JOIN).
-- Hours before the first forecast are included, with forecast and error NULL.
-- Only the latest publication is kept.
CREATE TABLE IF NOT EXISTS report_published (
  county INT NOT NULL COMMENT 'County ID.',
  is_business BOOLEAN NOT NULL COMMENT 'true = business, false = household.',
  product_type INT NOT NULL COMMENT 'Contract type code, 0 to 3.',
  is_consumption BOOLEAN NOT NULL COMMENT 'true = consumption, false = production.',
  hour_local TIMESTAMP_NTZ NOT NULL COMMENT 'Hour start as labelled in the source. No time-zone conversion.',
  local_date DATE COMMENT 'Date of hour_local.',
  county_name STRING COMMENT 'From dim_county.',
  product_type_name STRING COMMENT 'From dim_product_type.',
  actual_kwh DOUBLE COMMENT 'Fact energy_kwh. NULL on PENDING_ACTUAL rows and where the source target is missing.',
  forecast_kwh DOUBLE COMMENT 'Prediction. NULL on NO_FORECAST rows.',
  error_kwh DOUBLE COMMENT 'forecast_kwh minus actual_kwh. NULL unless MATCHED and actual_kwh is not NULL.',
  electricity_price_eur_mwh DOUBLE COMMENT 'Hourly price, EUR/MWh. NULL on forecast-only rows and where the source has no price.',
  gas_price_low_eur_mwh DOUBLE COMMENT 'Lowest gas price of the day, EUR/MWh. NULL on forecast-only rows and where the source has no price.',
  gas_price_high_eur_mwh DOUBLE COMMENT 'Highest gas price of the day, EUR/MWh. NULL on forecast-only rows and where the source has no price.',
  row_status STRING COMMENT 'MATCHED = fact and forecast rows exist. PENDING_ACTUAL = forecast only. NO_FORECAST = fact only. MATCHED can have a NULL actual_kwh.',
  origin_model_version STRING COMMENT 'model_version of the forecast. NULL on NO_FORECAST rows.',
  publication_id STRING COMMENT 'Published batch. One value for the whole table.',
  published_at TIMESTAMP COMMENT 'Time this publication was staged.',
  reporting_cutoff INT COMMENT 'Highest max_data_block_id among the fact rows included.',
  as_of_date DATE COMMENT 'Replayed day the newest forecast in this publication was issued. Same for every row.',
  day_offset INT COMMENT 'Days from as_of_date to local_date. Tomorrow = 1, today = 0, yesterday = -1.',
  gold_origin_manifest_id STRING COMMENT 'Manifest behind the fact rows.',
  forecast_origin_manifest_id STRING COMMENT 'Manifest behind the forecast rows.',
  gold_fingerprint DECIMAL(38,0) COMMENT 'Content hash of the gold input.',
  predictions_fingerprint DECIMAL(38,0) COMMENT 'Content hash of the predictions input.'
)
USING DELTA
COMMENT 'Read by the dashboard for charts 1 to 4 and 6: actual, forecast and error per segment and hour, over the full history.';

-- One row per county x is_consumption x hour (chart 5).
-- Built from fact_energy_hourly by its own MERGE. county_name comes from dim_county.
CREATE TABLE IF NOT EXISTS gold_energy_price_hourly (
  county INT NOT NULL COMMENT 'County ID.',
  is_consumption BOOLEAN NOT NULL COMMENT 'true = consumption, false = production.',
  hour_local TIMESTAMP_NTZ NOT NULL COMMENT 'Hour start as labelled in the source. No time-zone conversion.',
  local_date DATE COMMENT 'Date of hour_local.',
  county_name STRING COMMENT 'From dim_county, so chart 5 needs no lookup.',
  energy_kwh DOUBLE COMMENT 'SUM of fact energy_kwh over is_business and product_type. NULL when no segment of the hour has a value.',
  electricity_price_eur_mwh DOUBLE COMMENT 'The one price for the hour, EUR/MWh. NULL where the source has no price.'
)
USING DELTA
COMMENT 'Energy against the hourly electricity price per county, direction and hour, for chart 5.';

-- Part 2. Primary and foreign keys. Unity Catalog records them but does not enforce them. Each is added when it is missing.

ALTER TABLE dim_county ADD CONSTRAINT dim_county_pk PRIMARY KEY (county);
ALTER TABLE dim_product_type ADD CONSTRAINT dim_product_type_pk PRIMARY KEY (product_type);
ALTER TABLE dim_date ADD CONSTRAINT dim_date_pk PRIMARY KEY (local_date);

ALTER TABLE fact_energy_hourly ADD CONSTRAINT fact_energy_hourly_pk
  PRIMARY KEY (county, is_business, product_type, is_consumption, hour_local);
ALTER TABLE fact_energy_hourly ADD CONSTRAINT fact_energy_hourly_county_fk
  FOREIGN KEY (county) REFERENCES dim_county (county);
ALTER TABLE fact_energy_hourly ADD CONSTRAINT fact_energy_hourly_product_type_fk
  FOREIGN KEY (product_type) REFERENCES dim_product_type (product_type);
ALTER TABLE fact_energy_hourly ADD CONSTRAINT fact_energy_hourly_date_fk
  FOREIGN KEY (local_date) REFERENCES dim_date (local_date);

ALTER TABLE report_published ADD CONSTRAINT report_published_pk
  PRIMARY KEY (county, is_business, product_type, is_consumption, hour_local);
ALTER TABLE report_published ADD CONSTRAINT report_published_county_fk
  FOREIGN KEY (county) REFERENCES dim_county (county);
ALTER TABLE report_published ADD CONSTRAINT report_published_product_type_fk
  FOREIGN KEY (product_type) REFERENCES dim_product_type (product_type);
ALTER TABLE report_published ADD CONSTRAINT report_published_date_fk
  FOREIGN KEY (local_date) REFERENCES dim_date (local_date);

ALTER TABLE gold_energy_price_hourly ADD CONSTRAINT gold_energy_price_hourly_pk
  PRIMARY KEY (county, is_consumption, hour_local);
ALTER TABLE gold_energy_price_hourly ADD CONSTRAINT gold_energy_price_hourly_county_fk
  FOREIGN KEY (county) REFERENCES dim_county (county);
ALTER TABLE gold_energy_price_hourly ADD CONSTRAINT gold_energy_price_hourly_date_fk
  FOREIGN KEY (local_date) REFERENCES dim_date (local_date);
