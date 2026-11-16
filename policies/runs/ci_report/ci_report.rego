# METADATA
# title: ci_report
# description: A pull request's CI run kept a readable gate report, read by its run id.
package runs.ci_report

import rego.v1

report := input.ci_report

gh_failed if {
	some call in report.calls
	call.exit_code != 0
}

# METADATA
# title: The report request is supplied, never assumed
# custom:
#   code: ERR_CI_REPORT_INPUT_MISSING
deny contains denial if {
	not input.ci_report
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no ci_report input: an absent request would read as a report found",
	}
}

# METADATA
# title: Exactly one pull request number is given
# custom:
#   code: ERR_CI_REPORT_NOT_A_NUMBER
deny contains denial if {
	report.number == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%q is not one pull request number", [report.request]),
	}
}

# METADATA
# title: Every gh call succeeded
# custom:
#   code: ERR_CI_REPORT_GH_FAILED
deny contains denial if {
	some call in report.calls
	call.exit_code != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("gh %s exited %d", [concat(" ", call.args), call.exit_code]),
	}
}

# METADATA
# title: The pull request's head has a completed CI run
# custom:
#   code: ERR_CI_REPORT_NO_RUN
deny contains denial if {
	report.head_sha != null
	report.run_id == null
	not gh_failed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("no completed ci.yml run on %s, the head of #%d", [
			report.head_sha,
			report.number,
		]),
	}
}

# METADATA
# title: The run kept its gate report
# custom:
#   code: ERR_CI_REPORT_UNKEPT
deny contains denial if {
	report.artifact_kept == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %d kept no unexpired check-report artifact", [report.run_id]),
	}
}

# METADATA
# title: The kept report is a gate report
# custom:
#   code: ERR_CI_REPORT_UNREADABLE
deny contains denial if {
	report.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %d's check-report is not gate-report/v1", [report.run_id]),
	}
}

# METADATA
# title: The run's gate job was found
# custom:
#   code: ERR_CI_REPORT_GATE_JOB_MISSING
deny contains denial if {
	report.gate_job_found == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("run %d has no quality gate job to read steps from", [report.run_id]),
	}
}
