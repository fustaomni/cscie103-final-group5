# policies/runs/daily_completeness/daily_completeness.rego
# Each business date's completeness is judged against the frozen profile (B.35, COV-002).
package runs.daily_completeness

import rego.v1

required_fields := [
	"source_available_at",
	"expected_record_count",
	"received_record_count",
	"last_reconciled_at",
	"status",
]

required_slots := ["KNOWN_GAP", "INACTIVE", "LATE", "MISSING"]

required_statuses := ["PROVISIONAL", "COMPLETE", "CORRECTED", "FAILED"]

# METADATA
# title: ops_daily_completeness holds one row per business_date
# custom:
#   code: ERR_DAILY_COMPLETENESS_GRAIN
deny contains denial if {
	d := input.daily_completeness
	d.grain != "BUSINESS_DATE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "ops_daily_completeness holds one row per business_date",
	}
}

# METADATA
# title: Each completeness row carries its counts, reconciliation time and status
# custom:
#   code: ERR_DAILY_COMPLETENESS_FIELDS
deny contains denial if {
	d := input.daily_completeness
	d.row_fields != required_fields
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each row carries source_available_at, both counts, last_reconciled_at and status",
	}
}

# METADATA
# title: The expected count comes from the frozen expected-coverage profile
# custom:
#   code: ERR_DAILY_COMPLETENESS_EXPECTED
deny contains denial if {
	d := input.daily_completeness
	d.expected_from != "FROZEN_EXPECTED_COVERAGE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the expected count comes from the frozen expected-coverage profile",
	}
}

# METADATA
# title: Each missing slot is KNOWN_GAP, INACTIVE, LATE or MISSING
# custom:
#   code: ERR_DAILY_COMPLETENESS_SLOTS
deny contains denial if {
	d := input.daily_completeness
	d.missing_slot_states != required_slots
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each missing slot is KNOWN_GAP, INACTIVE, LATE or MISSING",
	}
}

# METADATA
# title: A missing slot is LATE before the 2-day cutoff and MISSING after it
# custom:
#   code: ERR_DAILY_COMPLETENESS_CUTOFF
deny contains denial if {
	d := input.daily_completeness
	d.late_cutoff_days != 2
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a missing slot is LATE before the 2-day cutoff and MISSING after it",
	}
}

# METADATA
# title: A day is PROVISIONAL, COMPLETE, CORRECTED or FAILED
# custom:
#   code: ERR_DAILY_COMPLETENESS_STATUSES
deny contains denial if {
	d := input.daily_completeness
	d.statuses != required_statuses
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a day is PROVISIONAL, COMPLETE, CORRECTED or FAILED",
	}
}

# METADATA
# title: A day is COMPLETE only when received equals expected
# custom:
#   code: ERR_DAILY_COMPLETENESS_COMPLETE
deny contains denial if {
	d := input.daily_completeness
	d.complete_when != "RECEIVED_EQUALS_EXPECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a day is COMPLETE only when received equals expected",
	}
}

# METADATA
# title: A day is FAILED when a slot is still MISSING after the cutoff
# custom:
#   code: ERR_DAILY_COMPLETENESS_FAILED
deny contains denial if {
	d := input.daily_completeness
	d.failed_when != "MISSING_AFTER_CUTOFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a day is FAILED when a slot is still MISSING after the cutoff",
	}
}
