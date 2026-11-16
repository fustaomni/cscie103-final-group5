# METADATA
# title: parity
# description: Every inventory entry is done in the plan, or declined by a decision (D.275).
package runs.parity

import rego.v1

# D.275, ported from cs1090a-data-science (its PI.107): parity judged from the plan rather than
# from the inventory's own hand-written state. An entry is settled when the step with its id is
# decided done by plan:status, or a decision with its id declines it. Deferred and superseded are
# not declined: deferring says not yet, and superseding says something else replaced the entry.

entries := object.get(input, ["plan_parity", "entries"], [])

settled(entry) if entry.step == "done"

settled(entry) if entry.decision_state == "declined"

why(entry) := $"the plan's decision is {entry.decision_state}, not declined" if {
	entry.decision_state != null
} else := $"its plan step is {entry.step}, not done" if {
	entry.step != null
} else := "the plan has neither a step nor a decision for it"

# METADATA
# title: The inventory is observed
# custom:
#   code: ERR_PARITY_UNOBSERVED
deny contains denial if {
	count(entries) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no inventory entries were observed, so parity cannot be judged",
	}
}

# METADATA
# title: Every entry is done or declined
# custom:
#   code: ERR_PARITY_OPEN
deny contains denial if {
	some entry in entries
	not settled(entry)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{entry.id} ({entry.name}): {why(entry)}",
	}
}

# METADATA
# title: Every capability built in a sibling reaches this repository
# custom:
#   code: ERR_PARITY_UPSTREAM_PENDING
deny contains denial if {
	some entry in entries
	entry.upstream == "pending"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{entry.id} ({entry.name}): built in the sibling, and its port here is still pending",
	}
}
