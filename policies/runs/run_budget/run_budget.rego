# policies/runs/run_budget/run_budget.rego
# Run failure, retries and alerts are gated before merge (F.3, F.29, OPS-002).
package runs.run_budget

import rego.v1

budget := input.run_budget.declared

wanted["timeout_seconds"] := budget.task_timeout_seconds

wanted["max_retries"] := budget.max_retries

wanted["min_retry_interval_millis"] := budget.min_retry_interval_millis

alert_paths := ["email_on_failure", "email_on_warning", "slack_on_failure", "slack_on_warning"]

# METADATA
# title: The bundle declares at least one job
# custom:
#   code: ERR_RUN_BUDGET_NO_JOB
deny contains denial if {
	count(input.run_budget.jobs) == 0
	denial := {"code": rego.metadata.rule().custom.code, "message": "the bundle declares no job"}
}

# METADATA
# title: Every job times out at the declared limit
# custom:
#   code: ERR_RUN_BUDGET_JOB_TIMEOUT
deny contains denial if {
	some job in input.run_budget.jobs
	job.timeout_seconds != budget.job_timeout_seconds
	said := $"{job.job} does not time out at {budget.job_timeout_seconds} seconds"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every job warns once a run passes the declared duration
# custom:
#   code: ERR_RUN_BUDGET_NO_WARNING
deny contains denial if {
	some job in input.run_budget.jobs
	not budget.warn_seconds in job.warn_seconds
	said := $"{job.job} does not warn at {budget.warn_seconds} seconds"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every job alerts email and Slack on failure and on the duration warning
# custom:
#   code: ERR_RUN_BUDGET_ALERT_PATH
deny contains denial if {
	some job in input.run_budget.jobs
	some path in alert_paths
	job[path] < 1
	said := $"{job.job} has no {path} alert"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every task times out at the declared limit and retries once after the declared interval
# custom:
#   code: ERR_RUN_BUDGET_TASK_RETRY
deny contains denial if {
	some job in input.run_budget.jobs
	some task in job.tasks
	some field, value in wanted
	task[field] != value
	said := $"{job.job}.{task.task} does not declare {field} = {value}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
