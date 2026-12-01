# policies/runs/merge_correctness/merge_correctness.rego
# One set-based MERGE reconciles gold with the whole pinned snapshot (B.37).
package runs.merge_correctness

import rego.v1

# METADATA
# title: The source sums valid silver up to the reporting cutoff block
# custom:
#   code: ERR_MERGE_CORRECTNESS_SOURCE
deny contains denial if {
	m := input.merge_correctness
	m.source != "SUM_VALID_SILVER_TO_REPORTING_CUTOFF_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the source sums valid silver up to the reporting cutoff block",
	}
}

# METADATA
# title: The source is the whole pinned silver snapshot
# custom:
#   code: ERR_MERGE_CORRECTNESS_SNAPSHOT
deny contains denial if {
	m := input.merge_correctness
	m.snapshot != "WHOLE_PINNED_SILVER_VERSION_AS_OF_MANIFEST"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the source is the whole pinned silver snapshot",
	}
}

# METADATA
# title: The MERGE matches on the grain
# custom:
#   code: ERR_MERGE_CORRECTNESS_KEY
deny contains denial if {
	m := input.merge_correctness
	m.merge_on != "GRAIN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the MERGE matches on the grain",
	}
}

# METADATA
# title: A changed total is updated
# custom:
#   code: ERR_MERGE_CORRECTNESS_CHANGED
deny contains denial if {
	m := input.merge_correctness
	m.changed_total != "UPDATE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a changed total is updated",
	}
}

# METADATA
# title: An equal total is left untouched
# custom:
#   code: ERR_MERGE_CORRECTNESS_EQUAL
deny contains denial if {
	m := input.merge_correctness
	m.equal_total != "UNTOUCHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an equal total is left untouched",
	}
}

# METADATA
# title: A new key is inserted
# custom:
#   code: ERR_MERGE_CORRECTNESS_NEW
deny contains denial if {
	m := input.merge_correctness
	m.new_key != "INSERT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a new key is inserted",
	}
}

# METADATA
# title: A key the source no longer holds is deleted
# custom:
#   code: ERR_MERGE_CORRECTNESS_ABSENT
deny contains denial if {
	m := input.merge_correctness
	m.not_matched_by_source != "DELETE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a key the source no longer holds is deleted",
	}
}

# METADATA
# title: A retry makes zero changes
# custom:
#   code: ERR_MERGE_CORRECTNESS_RETRY
deny contains denial if {
	m := input.merge_correctness
	m.retry != "ZERO_CHANGES"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a retry makes zero changes",
	}
}
