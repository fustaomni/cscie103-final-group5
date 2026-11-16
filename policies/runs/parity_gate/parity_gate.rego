# policies/runs/parity_gate/parity_gate.rego

# METADATA
# title: parity_gate
# description: While any sibling ledger entry is open, only a port of one may land.
package runs.parity_gate

import rego.v1

# METADATA
# title: The parity gate's evidence is supplied, never assumed
# custom:
#   code: ERR_PARITY_GATE_INPUT_MISSING
deny contains denial if {
	not input.parity_gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no parity_gate input: an absent reading would read as parity kept",
	}
}

# METADATA
# title: An open entry names the step that will port it
# custom:
#   code: ERR_PARITY_GATE_UNPLANNED
deny contains denial if {
	some entry in input.parity_gate.open
	entry.step == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{entry.id} ({entry.name}) is open with no step to port it; plan one first",
	}
}

# METADATA
# title: While entries are open, a branch ports one of them
# custom:
#   code: ERR_PARITY_GATE_OPEN
deny contains denial if {
	count(input.parity_gate.open) > 0
	count(input.parity_gate.porting) == 0
	ids := concat(", ", [entry.id | some entry in input.parity_gate.open])
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"sibling entries {ids} are open, and this branch names none of their steps",
	}
}
