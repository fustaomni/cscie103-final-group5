# policies/runs/bundle_repair/bundle_repair.rego

# METADATA
# title: bundle_repair
# description: Only a failed run of the prod daily job is repaired.
package runs.bundle_repair

import rego.v1

_request := input.bundle_repair

_failed := {"FAILED", "TIMEDOUT"}

# F.243: Databricks ends a job run whose task failed INTERNAL_ERROR, not TERMINATED, and names
# a run ending INTERNAL_ERROR as completed unsuccessfully. A run still in progress is not ended.
_ended := {"TERMINATED", "INTERNAL_ERROR"}

_repairable if {
	_request.run.state.life_cycle_state in _ended
	_request.run.state.result_state in _failed
}

# METADATA
# title: The repair request is supplied, never assumed
# custom:
#   code: ERR_BUNDLE_REPAIR_INPUT_MISSING
deny contains denial if {
	not input.bundle_repair
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bundle_repair input: an absent observation would read as a run to repair",
	}
}

# METADATA
# title: The run to repair was read
# custom:
#   code: ERR_BUNDLE_REPAIR_UNOBSERVED
deny contains denial if {
	_request.run == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} could not be read: nothing is repaired unread",
	}
}

# METADATA
# title: A repaired run has ended failed
# custom:
#   code: ERR_BUNDLE_REPAIR_NOT_FAILED
deny contains denial if {
	_request.run != null
	not _repairable
	life := _request.run.state.life_cycle_state
	result := object.get(_request.run.state, "result_state", null)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} is {life}/{result}, not a failed run",
	}
}

# METADATA
# title: A repaired run is a run of the prod daily job
# custom:
#   code: ERR_BUNDLE_REPAIR_OTHER_JOB
deny contains denial if {
	_request.run != null
	_request.run.run_name != _request.job
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} is of {_request.run.run_name}, not {_request.job}",
	}
}
