# policies/runs/file_identity/file_identity.rego
# An Enefit file is identified by its content: aliases add nothing, changed bytes are rejected (B.17, ING-001).
package runs.file_identity

import rego.v1

required_identity := ["source", "content_sha256"]

required_states := ["VALIDATED", "ADMITTED", "MATERIALIZED", "INGESTED"]

# METADATA
# title: A file's identity is its source and content SHA-256
# custom:
#   code: ERR_FILE_IDENTITY_KEY
deny contains denial if {
	i := input.file_identity
	i.identity != required_identity
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a file's identity must be its source and content SHA-256",
	}
}

# METADATA
# title: A file moves through its four states in order
# custom:
#   code: ERR_FILE_IDENTITY_STATES
deny contains denial if {
	i := input.file_identity
	i.states != required_states
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "file states must run VALIDATED > ADMITTED > MATERIALIZED > INGESTED",
	}
}

# METADATA
# title: An alias of admitted bytes expects no rows
# custom:
#   code: ERR_FILE_IDENTITY_ALIAS
deny contains denial if {
	i := input.file_identity
	i.alias_expected_rows != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an alias of admitted bytes must expect 0 rows",
	}
}

# METADATA
# title: Changed bytes at a known path are rejected
# custom:
#   code: ERR_FILE_IDENTITY_REPLACED
deny contains denial if {
	i := input.file_identity
	i.replaced != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "changed bytes at a known path must be REJECTED",
	}
}

# METADATA
# title: A materialized copy is never overwritten
# custom:
#   code: ERR_FILE_IDENTITY_OVERWRITE
deny contains denial if {
	i := input.file_identity
	i.allow_overwrites
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a materialized copy is never overwritten",
	}
}
