# policies/runs/idempotency/idempotency.rego
# A second run changes nothing (F.25, INT-002).
package runs.idempotency

import rego.v1

prior(name) := state if {
	some state in input.idempotency.first.tables
	state.table == name
}

# METADATA
# title: A second run over the same inputs keeps every row count
# custom:
#   code: ERR_SECOND_RUN_ROW_COUNT
deny contains denial if {
	some state in input.idempotency.second.tables
	state.row_count != prior(state.table).row_count
	said := sprintf(
		"%s has %d rows after the second run and %d after the first",
		[state.table, state.row_count, prior(state.table).row_count],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A second run over the same inputs keeps every content hash
# custom:
#   code: ERR_SECOND_RUN_CONTENT
deny contains denial if {
	some state in input.idempotency.second.tables
	state.content_hash != prior(state.table).content_hash
	said := sprintf(
		"%s content changed from %s to %s on the second run",
		[state.table, prior(state.table).content_hash, state.content_hash],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
