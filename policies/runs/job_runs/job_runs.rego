# policies/runs/job_runs/job_runs.rego

# METADATA
# title: job_runs
# description: A job's runs are listed from the one job its name names, never from a guess.
package runs.job_runs

import rego.v1

_request := input.job_runs

# METADATA
# title: The job runs request is supplied, never assumed
# custom:
#   code: ERR_JOB_RUNS_INPUT_MISSING
deny contains denial if {
	not input.job_runs
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no job_runs input: an absent observation would read as a job with no runs",
	}
}

# METADATA
# title: The workspace's jobs were listed
# custom:
#   code: ERR_JOB_RUNS_UNLISTED
deny contains denial if {
	_request.listed == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the workspace's jobs could not be listed, so no job is named",
	}
}

# METADATA
# title: A job's name ends with the name asked for
# custom:
#   code: ERR_JOB_RUNS_NO_JOB
deny contains denial if {
	_request.listed == true
	count(_request.matched) == 0
	job := _request.job
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"no job's name ends with {job}",
	}
}

# METADATA
# title: One job's name ends with the name asked for, never several
# custom:
#   code: ERR_JOB_RUNS_AMBIGUOUS
deny contains denial if {
	count(_request.matched) > 1
	job := _request.job
	n := count(_request.matched)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{n} jobs' names end with {job}: name one of them",
	}
}

# METADATA
# title: The one job's runs were read
# custom:
#   code: ERR_JOB_RUNS_UNREAD
deny contains denial if {
	count(_request.matched) == 1
	_request.runs == null
	name := _request.matched[0].name
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the runs of {name} could not be read, so none is reported",
	}
}
