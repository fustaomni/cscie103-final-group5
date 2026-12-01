# policies/runs/temporal_split/temporal_split.rego
# ML-003 (E.13): the temporal split and baseline (timeline, page 14).
package runs.temporal_split

import rego.v1

# METADATA
# title: The data is split by time
# custom:
#   code: ERR_TEMPORAL_SPLIT_BY_TIME
deny contains denial if {
	m := input.temporal_split
	m.split != "BY_TIME"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the data is split by time",
	}
}

# METADATA
# title: The split is never shuffled
# custom:
#   code: ERR_TEMPORAL_SPLIT_SHUFFLED
deny contains denial if {
	m := input.temporal_split
	m.shuffle != "NEVER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the split is never shuffled",
	}
}

# METADATA
# title: Validation is the 4 weeks before test
# custom:
#   code: ERR_TEMPORAL_SPLIT_VALIDATION
deny contains denial if {
	m := input.temporal_split
	m.validation_weeks != 4
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "validation is the 4 weeks before test",
	}
}

# METADATA
# title: Test is the final 8 weeks
# custom:
#   code: ERR_TEMPORAL_SPLIT_TEST
deny contains denial if {
	m := input.temporal_split
	m.test_weeks != 8
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "test is the final 8 weeks",
	}
}

# METADATA
# title: The test period is untouched until the final run
# custom:
#   code: ERR_TEMPORAL_SPLIT_TOUCHED
deny contains denial if {
	m := input.temporal_split
	m.test_period != "UNTOUCHED_UNTIL_FINAL_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the test period is untouched until the final run",
	}
}

# METADATA
# title: The model is chosen on validation, never on test
# custom:
#   code: ERR_TEMPORAL_SPLIT_SELECTION
deny contains denial if {
	m := input.temporal_split
	m.selection != "ON_VALIDATION_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the model is chosen on validation, never on test",
	}
}

# METADATA
# title: The baseline is seasonal naive from the latest eligible day
# custom:
#   code: ERR_TEMPORAL_SPLIT_BASELINE
deny contains denial if {
	m := input.temporal_split
	m.baseline != "SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the baseline is seasonal naive from the latest eligible day",
	}
}

# METADATA
# title: The metric is MAE
# custom:
#   code: ERR_TEMPORAL_SPLIT_METRIC
deny contains denial if {
	m := input.temporal_split
	m.metric != "MAE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the metric is MAE",
	}
}

# METADATA
# title: MAE is reported overall and by is_consumption beside the baseline
# custom:
#   code: ERR_TEMPORAL_SPLIT_REPORTED
deny contains denial if {
	m := input.temporal_split
	m.reported != "OVERALL_AND_BY_IS_CONSUMPTION_BESIDE_BASELINE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "MAE is reported overall and by is_consumption beside the baseline",
	}
}
