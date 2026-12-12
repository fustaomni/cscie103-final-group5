# policies/runs/run_output/run_output.rego

# METADATA
# title: run_output
# description: A failed run is reported from each failed task's own output, never assumed.
package runs.run_output

import rego.v1

_request := input.run_output

# METADATA
# title: The run output request is supplied, never assumed
# custom:
#   code: ERR_RUN_OUTPUT_INPUT_MISSING
deny contains denial if {
	not input.run_output
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no run_output input: an absent observation would read as a run with nothing wrong",
	}
}

# METADATA
# title: The job run was read
# custom:
#   code: ERR_RUN_OUTPUT_UNREAD
deny contains denial if {
	_request.run == null
	run := _request.run_id
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {run} could not be read: no failure is reported unread",
	}
}

# METADATA
# title: Every failed task's output was read from its own task run
# custom:
#   code: ERR_RUN_OUTPUT_TASK_UNREAD
deny contains denial if {
	some task in _request.failed
	task.error == null
	key := task.task_key
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the output of failed task {key} could not be read from its own run",
	}
}
