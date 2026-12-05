# policies/runs/source_lifecycle/source_lifecycle.rego
# Every Enefit source moves through its approval lifecycle, approved only with evidence (B.16, ING-010).
package runs.source_lifecycle

import rego.v1

required_states := ["UNPROFILED", "PROFILED", "APPROVED", "REVOKED"]

records(l, s) := [a | some a in l.approvals; a.source == s]

evidenced(a) if {
	a.profile != ""
	regex.match(`^[0-9a-f]{64}$`, a.schema_hash)
}

# METADATA
# title: The lifecycle declares its four states in order
# custom:
#   code: ERR_SOURCE_LIFECYCLE_STATES
deny contains denial if {
	l := input.source_lifecycle
	l.states != required_states
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the lifecycle does not declare UNPROFILED > PROFILED > APPROVED > REVOKED",
	}
}

# METADATA
# title: A source without approval is refused as SOURCE_NOT_APPROVED
# custom:
#   code: ERR_SOURCE_LIFECYCLE_REFUSAL
deny contains denial if {
	l := input.source_lifecycle
	l.refusal != "SOURCE_NOT_APPROVED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a source without approval must fail with SOURCE_NOT_APPROVED",
	}
}

# METADATA
# title: Every approval record names a declared source
# custom:
#   code: ERR_SOURCE_LIFECYCLE_UNDECLARED
deny contains denial if {
	l := input.source_lifecycle
	some a in l.approvals
	not a.source in l.sources
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{a.source} is approved but not a declared source",
	}
}

# METADATA
# title: Every declared source has an approval record
# custom:
#   code: ERR_SOURCE_LIFECYCLE_MISSING
deny contains denial if {
	l := input.source_lifecycle
	some s in l.sources
	count(records(l, s)) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{s} has no approval record",
	}
}

# METADATA
# title: Every declared source has one approval record
# custom:
#   code: ERR_SOURCE_LIFECYCLE_DUPLICATE
deny contains denial if {
	l := input.source_lifecycle
	some s in l.sources
	count(records(l, s)) > 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{s} has more than one approval record",
	}
}

# METADATA
# title: An approved source carries its profile and schema hash
# custom:
#   code: ERR_SOURCE_LIFECYCLE_EVIDENCE
deny contains denial if {
	l := input.source_lifecycle
	some a in l.approvals
	a.state == "APPROVED"
	not evidenced(a)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{a.source} is approved without its profile and schema hash",
	}
}
