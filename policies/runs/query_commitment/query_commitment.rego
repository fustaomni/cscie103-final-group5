# policies/runs/query_commitment/query_commitment.rego
# A security result is committed to the query that produced it (D.24, SEC-009).
package runs.query_commitment

import rego.v1

# METADATA
# title: Each security query runs through the Statement Execution API as the test user
# custom:
#   code: ERR_QUERY_COMMITMENT_CAPTURE
deny contains denial if {
	v := input.query_commitment
	v.capture != "STATEMENT_EXECUTION_API_AS_TEST_USER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each security query runs through the Statement Execution API as the test user",
	}
}

# METADATA
# title: The canonical record is written at once to the restricted Volume
# custom:
#   code: ERR_QUERY_COMMITMENT_RECORD
deny contains denial if {
	v := input.query_commitment
	v.record_written != "AT_ONCE_TO_RESTRICTED_VOLUME"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the canonical record is written at once to the restricted Volume",
	}
}

# METADATA
# title: The record names the statement, executor, warehouse, publication, policy and rows
# custom:
#   code: ERR_QUERY_COMMITMENT_FIELDS
deny contains denial if {
	v := input.query_commitment
	v.record_fields != "STATEMENT_EXECUTOR_WAREHOUSE_PUBLICATION_POLICY_ROWS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the record names the statement, executor, warehouse, publication, policy and rows",
	}
}

# METADATA
# title: Result rows are in a fixed order and typed JSON, each carrying its publication_id
# custom:
#   code: ERR_QUERY_COMMITMENT_ROWS
deny contains denial if {
	v := input.query_commitment
	v.row_form != "FIXED_ORDER_TYPED_JSON_WITH_PUBLICATION_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "result rows are in a fixed order and typed JSON, each carrying its publication_id",
	}
}

# METADATA
# title: The commitment is SHA-256 of the salt and the canonical record
# custom:
#   code: ERR_QUERY_COMMITMENT_HASH
deny contains denial if {
	v := input.query_commitment
	v.commitment != "SHA256_OF_SALT_AND_CANONICAL_RECORD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the commitment is SHA-256 of the salt and the canonical record",
	}
}

# METADATA
# title: The shared level holds only the commitment
# custom:
#   code: ERR_QUERY_COMMITMENT_SHARED
deny contains denial if {
	v := input.query_commitment
	v.shared_level != "COMMITMENT_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the shared level holds only the commitment",
	}
}

# METADATA
# title: The reviewer recomputes the commitment and matches the statement in query history
# custom:
#   code: ERR_QUERY_COMMITMENT_REVIEW
deny contains denial if {
	v := input.query_commitment
	v.review != "RECOMPUTE_AND_MATCH_QUERY_HISTORY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the reviewer recomputes the commitment and matches the statement in query history",
	}
}

# METADATA
# title: An arbitrary supplied hash is never accepted
# custom:
#   code: ERR_QUERY_COMMITMENT_SUPPLIED
deny contains denial if {
	v := input.query_commitment
	v.supplied_hash != "NEVER_ACCEPTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an arbitrary supplied hash is never accepted",
	}
}
