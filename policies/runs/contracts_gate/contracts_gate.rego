# policies/runs/contracts_gate/contracts_gate.rego

# METADATA
# title: contracts gate
# description: No governed layer implements code before its schema is agreed (C.1).
package runs.contracts_gate

import rego.v1

# METADATA
# title: The contracts gate observation is supplied, never assumed
# custom:
#   code: ERR_CONTRACTS_GATE_INPUT_MISSING
deny contains denial if {
	not input.contracts_gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no contracts gate input: an absent observation would read as no code ahead",
	}
}

# METADATA
# title: A layer holds code only once its schema is agreed
# custom:
#   code: ERR_CONTRACTS_GATE_CODE_BEFORE_SCHEMA
deny contains denial if {
	some layer in input.contracts_gate.layers
	layer.status != "agreed"
	some name in layer.implemented
	said := sprintf("%s implements %s while its schema is %s", [layer.package, name, layer.status])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
