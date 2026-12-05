# policies/runs/grader_handoff/grader_handoff.rego
# The grader evidence handoff keeps a shared and a restricted level (F.42, REL-002).
package runs.grader_handoff

import rego.v1

# METADATA
# title: Evidence has two levels, shared and restricted
# custom:
#   code: ERR_GRADER_HANDOFF_LEVELS
deny contains denial if {
	v := input.grader_handoff
	v.levels != "SHARED_AND_RESTRICTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "evidence has two levels, shared and restricted",
	}
}

# METADATA
# title: The shared level lives in repo docs/evidence/ with no login
# custom:
#   code: ERR_GRADER_HANDOFF_LOCATION
deny contains denial if {
	v := input.grader_handoff
	v.shared_location != "REPO_DOCS_EVIDENCE_NO_LOGIN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the shared level lives in repo docs/evidence/ with no login",
	}
}

# METADATA
# title: The shared level holds only allowlisted rows and salted commitments
# custom:
#   code: ERR_GRADER_HANDOFF_SHARED
deny contains denial if {
	v := input.grader_handoff
	v.shared_contents != "ALLOWLISTED_ROWS_AND_SALTED_COMMITMENTS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the shared level holds only allowlisted rows and salted commitments",
	}
}

# METADATA
# title: Each user's per-county result sits in a Volume readable only by that user's group
# custom:
#   code: ERR_GRADER_HANDOFF_RESTRICTED
deny contains denial if {
	v := input.grader_handoff
	v.restricted_level != "PER_USER_VOLUME_READABLE_BY_ITS_GROUP"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each user's per-county result sits in a Volume readable only by that user's group",
	}
}

# METADATA
# title: No per-county value enters the repo
# custom:
#   code: ERR_GRADER_HANDOFF_COUNTY
deny contains denial if {
	v := input.grader_handoff
	v.county_values != "NEVER_IN_REPO"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no per-county value enters the repo",
	}
}

# METADATA
# title: Each export lists generated_by, executed_as, classification and readers, reviewed
# custom:
#   code: ERR_GRADER_HANDOFF_EXPORT
deny contains denial if {
	v := input.grader_handoff
	v.export_listing != "GENERATED_BY_EXECUTED_AS_CLASSIFICATION_READERS_REVIEWED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each export lists generated_by, executed_as, classification and readers, reviewed",
	}
}

# METADATA
# title: A teammate who did not write the evaluator traces it from the shared level alone
# custom:
#   code: ERR_GRADER_HANDOFF_TRACE
deny contains denial if {
	v := input.grader_handoff
	v.independent_trace != "NON_AUTHOR_TRACES_FROM_SHARED_LEVEL"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a teammate who did not write the evaluator traces it from the shared level alone",
	}
}

# METADATA
# title: The security-hold trace shows PUBLISHED and SECURITY_HOLD, never VERIFIED
# custom:
#   code: ERR_GRADER_HANDOFF_HOLD
deny contains denial if {
	v := input.grader_handoff
	v.hold_trace != "PUBLISHED_AND_SECURITY_HOLD_NEVER_VERIFIED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the security-hold trace shows PUBLISHED and SECURITY_HOLD, never VERIFIED",
	}
}

# METADATA
# title: A batch outcome is six separate fields, never one SUCCESS
# custom:
#   code: ERR_GRADER_HANDOFF_OUTCOME
deny contains denial if {
	v := input.grader_handoff
	v.batch_outcome != "SIX_SEPARATE_FIELDS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch outcome is six separate fields, never one SUCCESS",
	}
}
