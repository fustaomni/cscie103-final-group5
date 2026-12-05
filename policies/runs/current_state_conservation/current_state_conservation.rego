# policies/runs/current_state_conservation/current_state_conservation.rego
# Every source_record_id holds one disposition and every sum is conserved per payload (B.31).
package runs.current_state_conservation

import rego.v1

# METADATA
# title: Distinct ids equal the sum over dispositions
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_IDENTITIES
deny contains denial if {
	m := input.current_state_conservation
	m.identities != "DISTINCT_IDS_EQUAL_DISPOSITION_SUM"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "distinct ids equal the sum over dispositions",
	}
}

# METADATA
# title: Every source_record_id holds exactly one disposition, never zero or two
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_ONE_EACH
deny contains denial if {
	m := input.current_state_conservation
	m.dispositions_per_id != "EXACTLY_ONE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every source_record_id holds exactly one disposition, never zero or two",
	}
}

# METADATA
# title: Aggregates reconcile through contributing ids, never raw row counts
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_AGGREGATES
deny contains denial if {
	m := input.current_state_conservation
	m.aggregates != "THROUGH_CONTRIBUTING_IDS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "aggregates reconcile through contributing ids, never raw row counts",
	}
}

# METADATA
# title: Quarantined records are counted as a disposition, never dropped
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_QUARANTINED
deny contains denial if {
	m := input.current_state_conservation
	m.quarantined != "COUNTED_AS_A_DISPOSITION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "quarantined records are counted as a disposition, never dropped",
	}
}

# METADATA
# title: Conservation is checked for every payload
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_PER_PAYLOAD
deny contains denial if {
	m := input.current_state_conservation
	m.checked != "PER_PAYLOAD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "conservation is checked for every payload",
	}
}

# METADATA
# title: Conservation allows zero tolerance
# custom:
#   code: ERR_CURRENT_STATE_CONSERVATION_TOLERANCE
deny contains denial if {
	m := input.current_state_conservation
	m.tolerance != "ZERO"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "conservation allows zero tolerance",
	}
}
