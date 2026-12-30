# policies/runs/requirements_matrix/requirements_matrix.rego
# Every course requirement is gated by what proves it (F.278).
package runs.requirements_matrix

import rego.v1

matrix := input.requirements_matrix

# METADATA
# title: A code requirement names a load-bearing obligation
# custom:
#   code: ERR_REQUIREMENT_UNKNOWN
deny contains denial if {
	some row in matrix.code
	not row.known
	said := $"{row.id} is no obligation of contracts/load-bearing-order.toml"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: A code requirement names a pre-merge proof
# custom:
#   code: ERR_REQUIREMENT_PRE_MERGE_MISSING
deny contains denial if {
	some row in matrix.code
	row.known
	count(row.pre_merge) == 0
	said := $"{row.id} names no pre-merge proof the plan holds"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: A code requirement names a check against the deployed system
# custom:
#   code: ERR_REQUIREMENT_DEPLOYED_MISSING
deny contains denial if {
	some row in matrix.code
	row.known
	count(row.deployed) == 0
	said := $"{row.id} names no runtime or release check against the deployed system"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: Every load-bearing obligation is a requirement of the matrix
# custom:
#   code: ERR_REQUIREMENT_UNMATRIXED
deny contains denial if {
	some id in matrix.unmatrixed
	said := $"{id} is a load-bearing obligation the requirements matrix leaves out"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: A requirement that is not code names its artifact
# custom:
#   code: ERR_REQUIREMENT_ARTIFACT_MISSING
deny contains denial if {
	some row in matrix.artifacts
	row.artifact == ""
	said := $"{row.id} names no artifact"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: A requirement that is not code is gated on a document evidence kind
# custom:
#   code: ERR_REQUIREMENT_KIND_UNDOCUMENTED
deny contains denial if {
	some row in matrix.artifacts
	not row.kind in matrix.document_kinds
	said := $"{row.id} is gated on {row.kind}, which is not a document evidence kind"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: No requirement is accepted from a UI click-through
# custom:
#   code: ERR_REQUIREMENT_UI_ACCEPTED
deny contains denial if {
	some row in array.concat(matrix.code, matrix.artifacts)
	row.accepted_by == "ui"
	said := $"{row.id} is accepted from a UI click-through, never by a gate or an artifact"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}
