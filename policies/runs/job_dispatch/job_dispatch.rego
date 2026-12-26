# policies/runs/job_dispatch/job_dispatch.rego

# METADATA
# title: job_dispatch
# description: A job prod deploys runs only through deploy.yml on a head the gate passed.
package runs.job_dispatch

import rego.v1

_request := input.job_dispatch

_unobserved contains field if {
	some field in ["head", "triggers", "gate", "targets"]
	_request[field] == null
}

# F.232: the declared points are read only when a failure is to be injected.
_unobserved contains "points" if {
	_request.inject != ""
	_request.points == null
}

# METADATA
# title: The job request is supplied, never assumed
# custom:
#   code: ERR_JOB_DISPATCH_INPUT_MISSING
deny contains denial if {
	not input.job_dispatch
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no job_dispatch input: an absent observation would read as cleared to run",
	}
}

# METADATA
# title: Every state a run depends on was read
# custom:
#   code: ERR_JOB_DISPATCH_UNOBSERVED
deny contains denial if {
	count(_unobserved) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_unobserved} could not be read: a run is never decided unread",
	}
}

# METADATA
# title: The job is one the prod target deploys
# custom:
#   code: ERR_JOB_DISPATCH_JOB_UNDECLARED
deny contains denial if {
	_request.deployed == null
	job := _request.job
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"prod deploys no single job named from {job}: nothing is run",
	}
}

# METADATA
# title: The deploy workflow declares a workflow_dispatch trigger
# custom:
#   code: ERR_JOB_DISPATCH_NOT_DISPATCHABLE
deny contains denial if {
	_request.triggers != null
	not "workflow_dispatch" in _request.triggers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_request.workflow} has no workflow_dispatch trigger: GitHub would refuse it",
	}
}

# METADATA
# title: The quality gate passed on the head the run deploys
# custom:
#   code: ERR_JOB_DISPATCH_GATE_NOT_PASSED
deny contains denial if {
	_request.gate != null
	_request.gate != "success"
	ref := _request.ref
	gate := _request.gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the quality gate on {ref} is {gate}, not success: nothing is run",
	}
}

# METADATA
# title: The target is one deploy.yml offers
# custom:
#   code: ERR_JOB_DISPATCH_TARGET_UNDECLARED
deny contains denial if {
	_request.targets != null
	not _request.target in _request.targets
	target := _request.target
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"deploy.yml offers no target {target}: nothing is run",
	}
}

# METADATA
# title: A landing block is a block number
# custom:
#   code: ERR_JOB_DISPATCH_THROUGH_INVALID
deny contains denial if {
	_request.through != ""
	not regex.match(`^[0-9]+$`, _request.through)
	through := _request.through
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"--through {through} is not a block number: nothing is run",
	}
}

# METADATA
# title: Only a staging replay lands through a block
# custom:
#   code: ERR_JOB_DISPATCH_THROUGH_ON_PROD
deny contains denial if {
	_request.through != ""
	_request.target == "prod"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "prod lands every block its schedule brings: --through is for a staging replay",
	}
}

# METADATA
# title: An injected failure names a point contracts/retry-recovery.toml declares
# custom:
#   code: ERR_JOB_DISPATCH_INJECT_UNDECLARED
deny contains denial if {
	_request.inject != ""
	_request.points != null
	not _request.inject in _request.points
	point := _request.inject
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{point} is no failure point contracts/retry-recovery.toml declares: nothing is run",
	}
}

# METADATA
# title: Only a staging replay unbinds through job:dispatch
# custom:
#   code: ERR_JOB_DISPATCH_UNBIND_ON_PROD
deny contains denial if {
	count(_request.unbind) > 0
	_request.target != "staging"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "only a staging replay unbinds through job:dispatch; prod unbinds through deploy:dispatch",
	}
}
