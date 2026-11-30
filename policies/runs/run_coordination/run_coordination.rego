# policies/runs/run_coordination/run_coordination.rego
# Jobs share the Free Edition quota by declared coordination, never preemption (F.34, INT-008).
package runs.run_coordination

import rego.v1

heavy_cutoff := "20:30"

required_statuses := ["DELAYED", "QUOTA_BLOCKED"]

missing_statuses contains status if {
	c := input.run_coordination
	some status in required_statuses
	not status in c.statuses
}

# METADATA
# title: Jobs stay within the 5 concurrent job tasks Free Edition allows
# custom:
#   code: ERR_RUN_COORDINATION_TASKS
deny contains denial if {
	c := input.run_coordination
	c.job_task_limit > 5
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "jobs must stay within the 5 concurrent job tasks Free Edition allows",
	}
}

# METADATA
# title: Every job runs with at most 1 concurrent run
# custom:
#   code: ERR_RUN_COORDINATION_CONCURRENCY
deny contains denial if {
	c := input.run_coordination
	c.max_concurrent_runs != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every job must run with at most 1 concurrent run",
	}
}

# METADATA
# title: A run beyond the limit queues
# custom:
#   code: ERR_RUN_COORDINATION_QUEUE
deny contains denial if {
	c := input.run_coordination
	c.queueing != "ENABLED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a run beyond the limit must queue",
	}
}

# METADATA
# title: A heavy run ends by 20:30 ET, before the daily job
# custom:
#   code: ERR_RUN_COORDINATION_SLOT
deny contains denial if {
	c := input.run_coordination
	c.heavy_runs_end > heavy_cutoff
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a heavy run must end by 20:30 ET, before the daily job",
	}
}

# METADATA
# title: A held or stopped run reports DELAYED or QUOTA_BLOCKED
# custom:
#   code: ERR_RUN_COORDINATION_STATUSES
deny contains denial if {
	count(missing_statuses) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a held or stopped run must report DELAYED or QUOTA_BLOCKED",
	}
}

# METADATA
# title: Priority is an operating policy, never preemption
# custom:
#   code: ERR_RUN_COORDINATION_PRIORITY
deny contains denial if {
	c := input.run_coordination
	c.priority != "OPERATING_POLICY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "priority must be an operating policy, never preemption",
	}
}
