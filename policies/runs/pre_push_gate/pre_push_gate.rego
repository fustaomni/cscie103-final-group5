# policies/runs/pre_push_gate/pre_push_gate.rego

# METADATA
# title: pre_push_gate
# description: A push proceeds on a clean pass recorded for its tree, or on the offline gate passing.
package runs.pre_push_gate

import rego.v1

# METADATA
# title: The gate's outcome is supplied, never assumed
# custom:
#   code: ERR_PRE_PUSH_GATE_INPUT_MISSING
deny contains denial if {
	not input.pre_push_gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no pre_push_gate input: an absent outcome would read as a gate passed",
	}
}

# METADATA
# title: A gate that ran passed
# custom:
#   code: ERR_PRE_PUSH_GATE_FAILED
deny contains denial if {
	input.pre_push_gate.reused == false
	input.pre_push_gate.exit_code != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the offline gate exited {input.pre_push_gate.exit_code} for tree {input.pre_push_gate.tree}",
	}
}
