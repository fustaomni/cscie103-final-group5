# policies/runs/dashboard_datasets/dashboard_datasets.rego
# Every dashboard dataset reads report_published through saved SQL (D.19, BI-001).
package runs.dashboard_datasets

import rego.v1

# METADATA
# title: Every dataset reads only report_published
# custom:
#   code: ERR_DASHBOARD_DATASETS_READS
deny contains denial if {
	v := input.dashboard_datasets
	v.reads != "REPORT_PUBLISHED_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every dataset reads only report_published",
	}
}

# METADATA
# title: Every dataset is a saved SQL query
# custom:
#   code: ERR_DASHBOARD_DATASETS_QUERIES
deny contains denial if {
	v := input.dashboard_datasets
	v.queries != "SAVED_SQL"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every dataset is a saved SQL query",
	}
}

# METADATA
# title: Every dataset names its columns explicitly
# custom:
#   code: ERR_DASHBOARD_DATASETS_COLUMNS
deny contains denial if {
	v := input.dashboard_datasets
	v.columns != "EXPLICIT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every dataset names its columns explicitly",
	}
}

# METADATA
# title: Date and county are dataset parameters
# custom:
#   code: ERR_DASHBOARD_DATASETS_PARAMETERS
deny contains denial if {
	v := input.dashboard_datasets
	absent := {"date", "county"} - {p | some p in v.parameters}
	count(absent) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "date and county are dataset parameters",
	}
}

# METADATA
# title: Every dataset shows batch_id and model_version
# custom:
#   code: ERR_DASHBOARD_DATASETS_SHOWS
deny contains denial if {
	v := input.dashboard_datasets
	unshown := {"batch_id", "model_version"} - {s | some s in v.shows}
	count(unshown) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every dataset shows batch_id and model_version",
	}
}

# METADATA
# title: Forecasts come only from the daily scoring task
# custom:
#   code: ERR_DASHBOARD_DATASETS_FORECASTS
deny contains denial if {
	v := input.dashboard_datasets
	v.forecasts_from != "SCORING_TASK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "forecasts come only from the daily scoring task",
	}
}

# METADATA
# title: The dashboard has exactly the six named charts
# custom:
#   code: ERR_DASHBOARD_DATASETS_CHARTS
deny contains denial if {
	v := input.dashboard_datasets
	v.charts != 6
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the dashboard has exactly the six named charts",
	}
}
