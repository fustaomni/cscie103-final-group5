# policies/runs/record_identity/record_identity.rego
# One id per record from bronze on, rescued data stops its batch, violations are keyed (B.21).
package runs.record_identity

import rego.v1

required_parts := ["source", "content_sha256", "source_row_number"]

required_keys := ["record_id", "rule_id"]

# METADATA
# title: A record id is its source, content SHA-256 and source row number
# custom:
#   code: ERR_RECORD_IDENTITY_PARTS
deny contains denial if {
	m := input.record_identity
	m.identity_parts != required_parts
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each record id is its source, content SHA-256 and source row number, exactly",
	}
}

# METADATA
# title: The record id is written once, into bronze
# custom:
#   code: ERR_RECORD_IDENTITY_WRITTEN
deny contains denial if {
	m := input.record_identity
	m.identity_written_in != "BRONZE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the record id is written once, into bronze, from the numbered copy",
	}
}

# METADATA
# title: The record id is never recomputed downstream
# custom:
#   code: ERR_RECORD_IDENTITY_RECOMPUTED
deny contains denial if {
	m := input.record_identity
	m.recomputed_downstream != false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the record id is never recomputed downstream",
	}
}

# METADATA
# title: Bronze parses in PERMISSIVE mode
# custom:
#   code: ERR_RECORD_IDENTITY_MODE
deny contains denial if {
	m := input.record_identity
	m.parse_mode != "PERMISSIVE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "bronze parses against the contract schema in PERMISSIVE mode",
	}
}

# METADATA
# title: Unparsed values are rescued into _rescued_data
# custom:
#   code: ERR_RECORD_IDENTITY_RESCUE
deny contains denial if {
	m := input.record_identity
	m.rescue_column != "_rescued_data"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "values bronze cannot parse are rescued into _rescued_data",
	}
}

# METADATA
# title: A batch holding rescued data raises before it is appended
# custom:
#   code: ERR_RECORD_IDENTITY_RESCUED
deny contains denial if {
	m := input.record_identity
	m.rescued_batch != "RAISE_BEFORE_APPEND"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch holding rescued data raises before it is appended",
	}
}

# METADATA
# title: A violation is keyed by record id and rule id
# custom:
#   code: ERR_RECORD_IDENTITY_KEYS
deny contains denial if {
	m := input.record_identity
	m.quarantine_keys != required_keys
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a violation is one row per record id and rule id",
	}
}

# METADATA
# title: A violation is written by MERGE, inserted only when not matched
# custom:
#   code: ERR_RECORD_IDENTITY_WRITE
deny contains denial if {
	m := input.record_identity
	m.quarantine_write != "MERGE_INSERT_WHEN_NOT_MATCHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a violation is written by MERGE and inserted only when not matched",
	}
}

# METADATA
# title: Silver merges on the business key
# custom:
#   code: ERR_RECORD_IDENTITY_SILVER
deny contains denial if {
	m := input.record_identity
	m.silver_merge_key != "BUSINESS_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver merges on the business key",
	}
}

# METADATA
# title: Idempotency comes from the keys, not txnAppId
# custom:
#   code: ERR_RECORD_IDENTITY_TXN
deny contains denial if {
	m := input.record_identity
	m.uses_txn_app_id != false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a replay is made idempotent by the keys, not by txnAppId",
	}
}
