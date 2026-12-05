# policies/runs/result_equivalence/result_equivalence.rego
# A published result is proven equal to its source, never assumed (B.44, PUB-006).
package runs.result_equivalence

import rego.v1

# METADATA
# title: Equality is proven by EXCEPT ALL in both directions
# custom:
#   code: ERR_RESULT_EQUIVALENCE_PROOF
deny contains denial if {
	v := input.result_equivalence
	v.proof != "EXCEPT_ALL_BOTH_WAYS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "equality is proven by EXCEPT ALL in both directions",
	}
}

# METADATA
# title: The proof compares key, values, status and lineage
# custom:
#   code: ERR_RESULT_EQUIVALENCE_COLUMNS
deny contains denial if {
	v := input.result_equivalence
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the proof compares key, values, status and lineage",
	}
	some needed in {"key", "values", "status", "lineage"}
	not needed in v.compared_columns
}

# METADATA
# title: Metadata is checked apart from the business columns
# custom:
#   code: ERR_RESULT_EQUIVALENCE_METADATA
deny contains denial if {
	v := input.result_equivalence
	v.metadata != "CHECKED_APART"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "metadata is checked apart from the business columns",
	}
}

# METADATA
# title: The fingerprint is a diagnostic, never the proof
# custom:
#   code: ERR_RESULT_EQUIVALENCE_FINGERPRINT
deny contains denial if {
	v := input.result_equivalence
	v.fingerprint != "DIAGNOSTIC_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fingerprint is a diagnostic, never the proof",
	}
}

# METADATA
# title: The fingerprint keeps nulls
# custom:
#   code: ERR_RESULT_EQUIVALENCE_NULLS
deny contains denial if {
	v := input.result_equivalence
	v.fingerprint_nulls != "KEPT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fingerprint keeps nulls",
	}
}

# METADATA
# title: The fingerprint reads time in UTC
# custom:
#   code: ERR_RESULT_EQUIVALENCE_ZONE
deny contains denial if {
	v := input.result_equivalence
	v.fingerprint_zone != "UTC"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fingerprint reads time in UTC",
	}
}
