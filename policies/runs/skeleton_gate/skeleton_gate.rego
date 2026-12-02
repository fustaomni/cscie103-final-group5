# policies/runs/skeleton_gate/skeleton_gate.rego
# The walking skeleton is gated before its run (F.21, INT-001).
package runs.skeleton_gate

import rego.v1

governed(component) if {
	some check in input.skeleton_gate.checks
	check.component == component
}

# METADATA
# title: Every governed check is still declared by the skeleton
# custom:
#   code: ERR_SKELETON_CHECK_DROPPED
deny contains denial if {
	some check in input.skeleton_gate.checks
	not check.component in input.skeleton_gate.components
	said := $"the skeleton no longer declares its {check.component} check"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every skeleton check names the contract that governs it
# custom:
#   code: ERR_SKELETON_CHECK_UNGOVERNED
deny contains denial if {
	some component in input.skeleton_gate.components
	not governed(component)
	said := $"the skeleton's {component} check names no governing contract"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A check names only a contract the registry holds
# custom:
#   code: ERR_SKELETON_CONTRACT_UNREGISTERED
deny contains denial if {
	some check in input.skeleton_gate.checks
	not check.governs in input.skeleton_gate.registered
	said := $"the {check.component} check names {check.governs}, which the registry does not hold"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
