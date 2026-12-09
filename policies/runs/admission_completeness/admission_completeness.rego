# policies/runs/admission_completeness/admission_completeness.rego
# One frozen listing per run; an admission-incomplete batch is never published (B.33).
package runs.admission_completeness

import rego.v1

required_candidates := ["admitted", "rejected", "aliases"]

required_complete := ["materialized", "checksum_match", "ingested", "one_disposition"]

# METADATA
# title: admit_files lists landing/<source> once, at its start
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_LISTING
deny contains denial if {
	m := input.admission_completeness
	m.listing != "ONCE_AT_START"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admit_files lists landing/<source> once, at its start",
	}
}

# METADATA
# title: The candidates are exactly the admitted, rejected and aliases
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_CANDIDATES
deny contains denial if {
	m := input.admission_completeness
	m.candidates_are != required_candidates
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the selected candidates are exactly the admitted, rejected and aliases",
	}
}

# METADATA
# title: Payloads pending recovery are reconciled apart
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_PENDING
deny contains denial if {
	m := input.admission_completeness
	m.pending_recovery != "RECONCILED_APART"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "payloads pending recovery are reconciled apart, never counted as candidates",
	}
}

# METADATA
# title: A file landing after the listing waits for the next run
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_LATE
deny contains denial if {
	m := input.admission_completeness
	m.late_arrival != "NEXT_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a file landing after the listing is selected by the next run",
	}
}

# METADATA
# title: A decision stays bound to its contract revision
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_DECISION
deny contains denial if {
	m := input.admission_completeness
	m.decision_bound_to != "CONTRACT_REVISION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a decision stays bound to its contract revision",
	}
}

# METADATA
# title: Admission completes only when every payload is materialized and ingested
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_COMPLETE
deny contains denial if {
	m := input.admission_completeness
	m.complete_requires != required_complete
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admission completes only when each payload is materialized, matched and ingested once",
	}
}

# METADATA
# title: An admission-incomplete batch is never published
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_INCOMPLETE
deny contains denial if {
	m := input.admission_completeness
	m.incomplete_batch != "NEVER_PUBLISHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an admission-incomplete batch is never published",
	}
}

# METADATA
# title: A forced publish after a crash is rejected
# custom:
#   code: ERR_ADMISSION_COMPLETENESS_FORCED
deny contains denial if {
	m := input.admission_completeness
	m.forced_publish != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a forced publish after a crash is rejected",
	}
}
