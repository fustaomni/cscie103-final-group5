# policies/runs/record_dispositions/record_dispositions.rego
# One current disposition per record, by the declared precedence; every count conserved (B.27).
package runs.record_dispositions

import rego.v1

required_dispositions := ["ACCEPTED_CURRENT", "SUPERSEDED", "DUPLICATE", "CONFLICTED", "QUARANTINED", "EXCLUDED"]

required_precedence := ["QUARANTINED", "CONFLICTED", "DUPLICATE", "SUPERSEDED", "ACCEPTED_CURRENT"]

# METADATA
# title: Each record takes one of the six declared dispositions
# custom:
#   code: ERR_RECORD_DISPOSITIONS_SET
deny contains denial if {
	m := input.record_dispositions
	m.dispositions != required_dispositions
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each record takes one of the six declared dispositions",
	}
}

# METADATA
# title: Dispositions follow QUARANTINED > CONFLICTED > DUPLICATE > SUPERSEDED > ACCEPTED_CURRENT
# custom:
#   code: ERR_RECORD_DISPOSITIONS_PRECEDENCE
deny contains denial if {
	m := input.record_dispositions
	m.precedence != required_precedence
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "dispositions follow QUARANTINED > CONFLICTED > DUPLICATE > SUPERSEDED > ACCEPTED_CURRENT",
	}
}

# METADATA
# title: Each bronze source_record_id has one current disposition
# custom:
#   code: ERR_RECORD_DISPOSITIONS_CURRENT
deny contains denial if {
	m := input.record_dispositions
	m.current != "ONE_PER_RECORD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each bronze source_record_id has one current disposition",
	}
}

# METADATA
# title: Duplicate and conflict detection compares only rule-passing records
# custom:
#   code: ERR_RECORD_DISPOSITIONS_SCOPE
deny contains denial if {
	m := input.record_dispositions
	m.conflict_scope != "RULE_PASSING_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "duplicate and conflict detection compares only rule-passing records",
	}
}

# METADATA
# title: The same key with a lower data_block_id is SUPERSEDED
# custom:
#   code: ERR_RECORD_DISPOSITIONS_SUPERSEDED
deny contains denial if {
	m := input.record_dispositions
	m.superseded != "LOWER_DATA_BLOCK_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the same key with a lower data_block_id is SUPERSEDED",
	}
}

# METADATA
# title: The accepted duplicate is the smallest source, content SHA-256 and row number
# custom:
#   code: ERR_RECORD_DISPOSITIONS_DUPLICATE
deny contains denial if {
	m := input.record_dispositions
	m.duplicate_winner != "SMALLEST_SOURCE_SHA_ROW"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the accepted duplicate is the smallest source, content SHA-256 and row number",
	}
}

# METADATA
# title: Distinct ids equal the sum over dispositions
# custom:
#   code: ERR_RECORD_DISPOSITIONS_CONSERVATION
deny contains denial if {
	m := input.record_dispositions
	m.conservation != "DISTINCT_IDS_EQUAL_DISPOSITIONS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "distinct ids equal the sum over dispositions",
	}
}

# METADATA
# title: Aggregates reconcile through contributing ids, never raw row counts
# custom:
#   code: ERR_RECORD_DISPOSITIONS_AGGREGATES
deny contains denial if {
	m := input.record_dispositions
	m.aggregates != "CONTRIBUTING_IDS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "aggregates reconcile through contributing ids, never raw row counts",
	}
}

# METADATA
# title: Bronze keeps every physical record and dedups only in silver
# custom:
#   code: ERR_RECORD_DISPOSITIONS_BRONZE
deny contains denial if {
	m := input.record_dispositions
	m.bronze != "EVERY_PHYSICAL_RECORD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "bronze keeps every physical record and dedups only in silver",
	}
}
