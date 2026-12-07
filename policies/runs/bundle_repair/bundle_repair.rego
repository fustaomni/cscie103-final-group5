# policies/runs/bundle_repair/bundle_repair.rego

# METADATA
# title: bundle_repair
# description: Only a failed run of the prod daily job is repaired.
package runs.bundle_repair

import rego.v1

_request := input.bundle_repair

_failed := {"FAILED", "TIMEDOUT"}

_repairable if {
	_request.run.state.life_cycle_state == "TERMINATED"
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
		"message": sprintf("run %v could not be read: nothing is repaired unread", [_request.run_id]),
	}
}

# METADATA
# title: A repaired run has ended failed
# custom:
#   code: ERR_BUNDLE_REPAIR_NOT_FAILED
deny contains denial if {
	_request.run != null
	not _repairable
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %v is %v/%v, not a failed run", [
			_request.run_id,
			_request.run.state.life_cycle_state,
			object.get(_request.run.state, "result_state", null),
		]),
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
		"message": sprintf("run %v is of %v, not %v", [_request.run_id, _request.run.run_name, _request.job]),
	}
}
