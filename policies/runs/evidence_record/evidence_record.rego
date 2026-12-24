# policies/runs/evidence_record/evidence_record.rego

# METADATA
# title: evidence_record
# description: Only a terminal run of the daily job, as a target deploying main names it, is kept.
package runs.evidence_record

import rego.v1

_request := input.evidence_record

_terminal := {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}

# The names a recorded run may carry (F.264): the prod job, and each name it deploys under.
_accepted contains _request.job

_accepted contains name if some name in _request.jobs

_names := concat(", ", _accepted)

# METADATA
# title: The evidence request is supplied, never assumed
# custom:
#   code: ERR_EVIDENCE_RECORD_INPUT_MISSING
deny contains denial if {
	not input.evidence_record
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no evidence_record input: an absent observation would read as a run to record",
	}
}

# METADATA
# title: The run to record was read
# custom:
#   code: ERR_EVIDENCE_RECORD_UNOBSERVED
deny contains denial if {
	_request.run == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} could not be read: nothing is recorded unread",
	}
}

# METADATA
# title: A recorded run has reached a terminal life-cycle state
# custom:
#   code: ERR_EVIDENCE_RECORD_NOT_TERMINAL
deny contains denial if {
	_request.run != null
	not _request.run.state.life_cycle_state in _terminal
	state := _request.run.state.life_cycle_state
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} is {state}, not finished",
	}
}

# METADATA
# title: A recorded run is a run of the daily job a target deploying main names
# custom:
#   code: ERR_EVIDENCE_RECORD_OTHER_JOB
deny contains denial if {
	_request.run != null
	_request.run.run_name != _request.job
	not _request.run.run_name in _accepted
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {_request.run_id} is of {_request.run.run_name}, not {_names}",
	}
}
