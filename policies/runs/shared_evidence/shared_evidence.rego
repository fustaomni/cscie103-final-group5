# policies/runs/shared_evidence/shared_evidence.rego
# Shared evidence is an allowlist, never a copy of an operational table (D.23, SEC-008).
package runs.shared_evidence

import rego.v1

# METADATA
# title: The exporter writes only the allowlisted fields
# custom:
#   code: ERR_SHARED_EVIDENCE_ALLOWLIST
deny contains denial if {
	v := input.shared_evidence
	v.export_mode != "ALLOWLIST_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the exporter writes only the allowlisted fields",
	}
}

# METADATA
# title: Every field outside the allowlist is dropped
# custom:
#   code: ERR_SHARED_EVIDENCE_OTHER_FIELDS
deny contains denial if {
	v := input.shared_evidence
	v.other_fields != "DROPPED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every field outside the allowlist is dropped",
	}
}

# METADATA
# title: Raw probe rows and per-county counts stay at the restricted level
# custom:
#   code: ERR_SHARED_EVIDENCE_RAW_PROBE
deny contains denial if {
	v := input.shared_evidence
	v.raw_probe != "RESTRICTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "raw probe rows and per-county counts stay at the restricted level",
	}
}

# METADATA
# title: No county identifier or value reaches the shared level
# custom:
#   code: ERR_SHARED_EVIDENCE_COUNTY
deny contains denial if {
	v := input.shared_evidence
	v.county_values != "NEVER_SHARED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no county identifier or value reaches the shared level",
	}
}

# METADATA
# title: Each result is shared as a salted SHA-256 commitment
# custom:
#   code: ERR_SHARED_EVIDENCE_COMMITMENT
deny contains denial if {
	v := input.shared_evidence
	v.commitment != "SALTED_SHA256"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each result is shared as a salted SHA-256 commitment",
	}
}

# METADATA
# title: An authorized reviewer recomputes the commitment from its statement_id
# custom:
#   code: ERR_SHARED_EVIDENCE_RECOMPUTE
deny contains denial if {
	v := input.shared_evidence
	v.recompute != "REVIEWER_BY_STATEMENT_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an authorized reviewer recomputes the commitment from its statement_id",
	}
}

# METADATA
# title: The shared file's schema differs from the allowlist by nothing
# custom:
#   code: ERR_SHARED_EVIDENCE_SCHEMA
deny contains denial if {
	v := input.shared_evidence
	v.schema_diff != "ZERO"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the shared file's schema differs from the allowlist by nothing",
	}
}
