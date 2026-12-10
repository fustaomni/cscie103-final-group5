# policies/runs/check_run/check_run.rego

# METADATA
# title: check_run
# description: A pull request's named check runs are read, never assumed, and each failed one is named.
package runs.check_run

import rego.v1

failed_conclusions := {"failure", "timed_out", "cancelled", "action_required", "stale"}

# METADATA
# title: The check run request is supplied, never assumed
# custom:
#   code: ERR_CHECK_RUN_INPUT_MISSING
deny contains denial if {
	not input.check_run
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no check_run input: an absent request would read as a passing check",
	}
}

# METADATA
# title: gh api answered with the pull request's check runs and the answer parsed
# custom:
#   code: ERR_CHECK_RUN_UNREADABLE
deny contains denial if {
	input.check_run.readable == false
	said := "gh api gave no answer that parses as the %s check runs on pull request %d"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.check_run.check, input.check_run.pull]),
	}
}

# METADATA
# title: The named check has a run on the pull request's head commit
# custom:
#   code: ERR_CHECK_RUN_ABSENT
deny contains denial if {
	input.check_run.readable == true
	count(input.check_run.runs) == 0
	said := "no %s check run on pull request %d's head %s"
	facts := [input.check_run.check, input.check_run.pull, input.check_run.head]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, facts),
	}
}

# METADATA
# title: Every run of the named check on the head commit concluded acceptably
# custom:
#   code: ERR_CHECK_RUN_FAILED
deny contains denial if {
	said := "%s concluded %s: %s -- %s (%s)"
	some one in input.check_run.runs
	one.conclusion in failed_conclusions
	facts := [one.name, one.conclusion, one.title, one.summary, one.url]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, facts),
	}
}
