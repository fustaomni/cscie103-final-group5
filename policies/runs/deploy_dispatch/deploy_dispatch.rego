# policies/runs/deploy_dispatch/deploy_dispatch.rego

# METADATA
# title: deploy_dispatch
# description: Prod is deployed only through a dispatchable deploy.yml on a head the gate passed.
package runs.deploy_dispatch

import rego.v1

_request := input.deploy_dispatch

_unobserved contains field if {
	some field in ["head", "triggers", "gate"]
	_request[field] == null
}

# METADATA
# title: The deploy request is supplied, never assumed
# custom:
#   code: ERR_DEPLOY_DISPATCH_INPUT_MISSING
deny contains denial if {
	not input.deploy_dispatch
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deploy_dispatch input: an absent observation would read as cleared to deploy",
	}
}

# METADATA
# title: Every state a deploy depends on was read
# custom:
#   code: ERR_DEPLOY_DISPATCH_UNOBSERVED
deny contains denial if {
	count(_unobserved) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_unobserved} could not be read: a deploy is never decided unread",
	}
}

# METADATA
# title: The deploy workflow declares a workflow_dispatch trigger
# custom:
#   code: ERR_DEPLOY_DISPATCH_NOT_DISPATCHABLE
deny contains denial if {
	_request.triggers != null
	not "workflow_dispatch" in _request.triggers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%v has no workflow_dispatch trigger: GitHub would refuse it", [_request.workflow]),
	}
}

# METADATA
# title: The quality gate passed on the head being deployed
# custom:
#   code: ERR_DEPLOY_DISPATCH_GATE_NOT_PASSED
deny contains denial if {
	_request.gate != null
	_request.gate != "success"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the quality gate on %v is %v, not success: nothing is deployed", [_request.ref, _request.gate]),
	}
}
