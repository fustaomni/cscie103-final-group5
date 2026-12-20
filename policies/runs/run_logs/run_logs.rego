# policies/runs/run_logs/run_logs.rego

# METADATA
# title: run_logs
# description: A workflow run is read by its id, never assumed, and each reason it ended is named.
package runs.run_logs

import rego.v1

failed_conclusions := {"failure", "cancelled", "timed_out", "startup_failure", "action_required"}

# METADATA
# title: The run request is supplied, never assumed
# custom:
#   code: ERR_RUN_LOGS_INPUT_MISSING
deny contains denial if {
	not input.run_logs
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no run_logs input: an absent request would read as a passing run",
	}
}

# METADATA
# title: gh answered with the run's jobs and the answer parsed
# custom:
#   code: ERR_RUN_LOGS_UNREADABLE
deny contains denial if {
	input.run_logs.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %d is not readable through gh run view", [input.run_logs.run]),
	}
}

# METADATA
# title: Each step or job that ended unsuccessfully is named
# custom:
#   code: ERR_RUN_LOGS_STEP_FAILED
deny contains denial if {
	said := "run %d: %s"
	some entry in input.run_logs.not_successful
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.run_logs.run, entry]),
	}
}

# METADATA
# title: Each error line a failed step logged is named
# custom:
#   code: ERR_RUN_LOGS_ERROR_LINE
deny contains denial if {
	said := "run %d logged: %s"
	some line in input.run_logs.signals
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.run_logs.run, line]),
	}
}

# METADATA
# title: A failed run always says why
# custom:
#   code: ERR_RUN_LOGS_UNEXPLAINED
deny contains denial if {
	input.run_logs.conclusion in failed_conclusions
	not input.run_logs.cancelled
	count(input.run_logs.not_successful) == 0
	count(input.run_logs.signals) == 0
	said := "run %d concluded %s and no step, job or log line says why"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.run_logs.run, input.run_logs.conclusion]),
	}
}

# METADATA
# title: A cancelled run is named as cancelled, with the jobs that never ran (F.223)
# custom:
#   code: ERR_RUN_LOGS_CANCELLED
deny contains denial if {
	input.run_logs.cancelled == true
	said := "run %d was cancelled before it finished; jobs that never ran: %s"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.run_logs.run, concat(", ", input.run_logs.never_ran)]),
	}
}
