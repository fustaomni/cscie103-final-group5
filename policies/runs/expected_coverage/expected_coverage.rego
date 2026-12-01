# policies/runs/expected_coverage/expected_coverage.rego
# The expected coverage is a frozen, versioned profile, changed only by a reviewed PR (B.34, COV-001).
package runs.expected_coverage

import rego.v1

required_hours := [23, 24, 25]

required_dating := ["valid_from", "valid_to", "profile_version"]

allowed_changes := ["APPEND", "CLOSE_WITH_VALID_TO"]

# METADATA
# title: The expected coverage is built once from the training period
# custom:
#   code: ERR_EXPECTED_COVERAGE_SOURCE
deny contains denial if {
	e := input.expected_coverage
	e.built_from != "TRAINING_PERIOD_ONCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the expected coverage is built once from the training period, never from the day checked",
	}
}

# METADATA
# title: A local day has 23, 24 or 25 hours
# custom:
#   code: ERR_EXPECTED_COVERAGE_HOURS
deny contains denial if {
	e := input.expected_coverage
	e.local_day_hours != required_hours
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a local day has 23, 24 or 25 hours across clock changes",
	}
}

# METADATA
# title: Each profile row is effective-dated
# custom:
#   code: ERR_EXPECTED_COVERAGE_DATING
deny contains denial if {
	e := input.expected_coverage
	e.effective_dating != required_dating
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each profile row carries valid_from, valid_to and profile_version",
	}
}

# METADATA
# title: Profile rows are only appended or closed, never edited
# custom:
#   code: ERR_EXPECTED_COVERAGE_CHANGES
deny contains denial if {
	e := input.expected_coverage
	e.row_changes != allowed_changes
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "profile rows are only appended or closed with valid_to, never edited",
	}
}

# METADATA
# title: A profile change goes only through a reviewed contract PR
# custom:
#   code: ERR_EXPECTED_COVERAGE_PATH
deny contains denial if {
	e := input.expected_coverage
	e.change_path != "REVIEWED_CONTRACT_PR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a profile change goes only through a reviewed contract PR",
	}
}

# METADATA
# title: A unit outside the profile is reported and counted
# custom:
#   code: ERR_EXPECTED_COVERAGE_UNEXPECTED
deny contains denial if {
	e := input.expected_coverage
	e.unexpected_unit != "REPORTED_COUNTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a unit outside the profile is reported and counted, never ignored",
	}
}

# METADATA
# title: A profiled unit absent 7 days is flagged for review
# custom:
#   code: ERR_EXPECTED_COVERAGE_ABSENT
deny contains denial if {
	e := input.expected_coverage
	e.absent_review_days != 7
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a profiled unit absent 7 days is flagged for review",
	}
}

# METADATA
# title: Recomputing every past day differs by 0 rows
# custom:
#   code: ERR_EXPECTED_COVERAGE_RECOMPUTE
deny contains denial if {
	e := input.expected_coverage
	e.recompute_diff_rows != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "recomputing every past day must differ by 0 rows",
	}
}
