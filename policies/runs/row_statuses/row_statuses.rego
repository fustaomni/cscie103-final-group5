# policies/runs/row_statuses/row_statuses.rego
# Every report_published row carries one of three statuses, scored only if MATCHED (D.26, BI-002).
package runs.row_statuses

import rego.v1

# METADATA
# title: Every row carries one of the three statuses
# custom:
#   code: ERR_ROW_STATUSES_STATUSES
deny contains denial if {
	v := input.row_statuses
	{s | some s in v.statuses} != {"MATCHED", "PENDING_ACTUAL", "NO_FORECAST"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every row carries one of the three statuses",
	}
}

# METADATA
# title: The error is computed only on MATCHED rows
# custom:
#   code: ERR_ROW_STATUSES_ERROR
deny contains denial if {
	v := input.row_statuses
	v.error_on != "MATCHED_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the error is computed only on MATCHED rows",
	}
}

# METADATA
# title: No grain key repeats in report_published
# custom:
#   code: ERR_ROW_STATUSES_DUPLICATES
deny contains denial if {
	v := input.row_statuses
	v.duplicate_grain_keys != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no grain key repeats in report_published",
	}
}

# METADATA
# title: Every prediction is kept, pending its actual
# custom:
#   code: ERR_ROW_STATUSES_PREDICTIONS
deny contains denial if {
	v := input.row_statuses
	v.predictions_kept != "EVERY_PREDICTION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every prediction is kept, pending its actual",
	}
}

# METADATA
# title: Every actual is kept, with or without a forecast
# custom:
#   code: ERR_ROW_STATUSES_ACTUALS
deny contains denial if {
	v := input.row_statuses
	v.actuals_kept != "EVERY_ACTUAL"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every actual is kept, with or without a forecast",
	}
}

# METADATA
# title: Energy totals equal the fact totals
# custom:
#   code: ERR_ROW_STATUSES_TOTALS
deny contains denial if {
	v := input.row_statuses
	v.energy_totals != "EQUAL_FACT_TOTALS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "energy totals equal the fact totals",
	}
}

# METADATA
# title: The statuses are checked as both regional test users
# custom:
#   code: ERR_ROW_STATUSES_READERS
deny contains denial if {
	v := input.row_statuses
	absent := {"harju_readers", "other_counties_readers"} - {g | some g in v.checked_as}
	count(absent) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the statuses are checked as both regional test users",
	}
}
