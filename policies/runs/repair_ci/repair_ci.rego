# policies/runs/repair_ci/repair_ci.rego

# METADATA
# title: repair_ci
# description: A prod run is repaired as the CI principal only through a gated, declared step.
package runs.repair_ci

import rego.v1

_request := input.repair_ci

_unobserved contains field if {
	some field in ["head", "triggers", "gate", "repairs"]
	_request[field] == null
}

# METADATA
# title: The repair request is supplied, never assumed
# custom:
#   code: ERR_REPAIR_CI_INPUT_MISSING
deny contains denial if {
	not input.repair_ci
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no repair_ci input: an absent observation would read as cleared to repair",
	}
}

# METADATA
# title: Every state the dispatch depends on was read
# custom:
#   code: ERR_REPAIR_CI_UNOBSERVED
deny contains denial if {
	count(_unobserved) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_unobserved} could not be read: no run is repaired unread",
	}
}

# METADATA
# title: The deploy workflow declares a workflow_dispatch trigger
# custom:
#   code: ERR_REPAIR_CI_NOT_DISPATCHABLE
deny contains denial if {
	_request.triggers != null
	not "workflow_dispatch" in _request.triggers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_request.workflow} has no workflow_dispatch trigger: GitHub would refuse it",
	}
}

# METADATA
# title: The quality gate passed on the head that repairs
# custom:
#   code: ERR_REPAIR_CI_GATE_NOT_PASSED
deny contains denial if {
	_request.gate != null
	_request.gate != "success"
	ref := _request.ref
	gate := _request.gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the quality gate on {ref} is {gate}, not success: nothing is repaired",
	}
}

# METADATA
# title: The deploy workflow runs bundle:repair on a repair dispatch
# custom:
#   code: ERR_REPAIR_CI_UNDECLARED
deny contains denial if {
	_request.repairs == false
	workflow := _request.workflow
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{workflow} has no step running bundle:repair on inputs.repair",
	}
}
