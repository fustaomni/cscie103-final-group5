# policies/runs/evidence_record/evidence_record.rego

# METADATA
# title: evidence_record
# description: Only a terminal run of the prod daily job is saved as evidence.
package runs.evidence_record

import rego.v1

_request := input.evidence_record

_terminal := {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}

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
		"message": sprintf("run %v could not be read: nothing is recorded unread", [_request.run_id]),
	}
}

# METADATA
# title: A recorded run has reached a terminal life-cycle state
# custom:
#   code: ERR_EVIDENCE_RECORD_NOT_TERMINAL
deny contains denial if {
	_request.run != null
	not _request.run.state.life_cycle_state in _terminal
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %v is %v, not finished", [_request.run_id, _request.run.state.life_cycle_state]),
	}
}

# METADATA
# title: A recorded run is a run of the prod daily job
# custom:
#   code: ERR_EVIDENCE_RECORD_OTHER_JOB
deny contains denial if {
	_request.run != null
	_request.run.run_name != _request.job
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %v is of %v, not %v", [_request.run_id, _request.run.run_name, _request.job]),
	}
}
