# policies/runs/violation_quarantine/violation_quarantine.rego
# One keyed violation row per record and rule; a replay changes nothing (B.26).
package runs.violation_quarantine

import rego.v1

required_key := ["source_record_id", "rule_id"]

required_order := ["quarantine_merge", "silver_merge"]

# METADATA
# title: One violation row per source_record_id and rule_id
# custom:
#   code: ERR_VIOLATION_QUARANTINE_KEY
deny contains denial if {
	m := input.violation_quarantine
	m.violation_key != required_key
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "one violation row per source_record_id and rule_id",
	}
}

# METADATA
# title: The quarantine MERGE inserts only keys not yet matched
# custom:
#   code: ERR_VIOLATION_QUARANTINE_WRITE
deny contains denial if {
	m := input.violation_quarantine
	m.quarantine_write != "MERGE_INSERT_UNMATCHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the quarantine MERGE inserts only keys not yet matched",
	}
}

# METADATA
# title: The quarantine MERGE runs before the silver MERGE
# custom:
#   code: ERR_VIOLATION_QUARANTINE_ORDER
deny contains denial if {
	m := input.violation_quarantine
	m.order != required_order
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the quarantine MERGE runs before the silver MERGE",
	}
}

# METADATA
# title: Silver merges on the business key
# custom:
#   code: ERR_VIOLATION_QUARANTINE_SILVER_KEY
deny contains denial if {
	m := input.violation_quarantine
	m.silver_key != "BUSINESS_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver merges on the business key",
	}
}

# METADATA
# title: A replay changes nothing
# custom:
#   code: ERR_VIOLATION_QUARANTINE_REPLAY
deny contains denial if {
	m := input.violation_quarantine
	m.replay != "NO_CHANGE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a replay changes nothing",
	}
}

# METADATA
# title: The keys make the write idempotent, never a txnAppId
# custom:
#   code: ERR_VIOLATION_QUARANTINE_IDEMPOTENCY
deny contains denial if {
	m := input.violation_quarantine
	m.idempotency_from != "KEYS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the keys make the write idempotent, never a txnAppId",
	}
}

# METADATA
# title: Violation ids are the same for any shuffle partition count
# custom:
#   code: ERR_VIOLATION_QUARANTINE_PARTITIONS
deny contains denial if {
	m := input.violation_quarantine
	m.partitions != "INVARIANT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "violation ids are the same for any shuffle partition count",
	}
}

# METADATA
# title: A file that bypasses admission fails the run, bronze unchanged
# custom:
#   code: ERR_VIOLATION_QUARANTINE_BYPASS
deny contains denial if {
	m := input.violation_quarantine
	m.admission_bypass != "RUN_FAILS_BRONZE_UNCHANGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a file that bypasses admission fails the run, bronze unchanged",
	}
}
