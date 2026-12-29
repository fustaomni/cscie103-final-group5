# policies/runs/trigger_timing/trigger_timing.rego
# The daily job runs at its declared time, zone and concurrency (F.28, OPS-001).
package runs.trigger_timing

import rego.v1

pause_states := {"PAUSED", "UNPAUSED"}

# F.276: the targets that run the schedule unattended; every other target keeps it paused.
unattended_targets := {"prod"}

# METADATA
# title: The bundle declares the job the timing names
# custom:
#   code: ERR_TRIGGER_TIMING_NO_JOB
deny contains denial if {
	input.trigger_timing.job == null
	declared := input.trigger_timing.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the bundle declares no job {declared.job}",
	}
}

# METADATA
# title: The job is scheduled at the declared time
# custom:
#   code: ERR_TRIGGER_TIMING_SCHEDULE
deny contains denial if {
	job := input.trigger_timing.job
	declared := input.trigger_timing.declared
	job.quartz_cron_expression != declared.quartz_cron_expression
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} is not scheduled at {declared.quartz_cron_expression}",
	}
}

# METADATA
# title: The job is scheduled in the declared time zone
# custom:
#   code: ERR_TRIGGER_TIMING_TIMEZONE
deny contains denial if {
	job := input.trigger_timing.job
	declared := input.trigger_timing.declared
	job.timezone_id != declared.timezone_id
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} is not scheduled in {declared.timezone_id}",
	}
}

# METADATA
# title: The job states whether its schedule is paused
# custom:
#   code: ERR_TRIGGER_TIMING_PAUSE
deny contains denial if {
	job := input.trigger_timing.job
	job != null
	not job.pause_status in pause_states
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} does not state whether its schedule is paused",
	}
}

# METADATA
# title: The job allows exactly the declared concurrent runs
# custom:
#   code: ERR_TRIGGER_TIMING_CONCURRENCY
deny contains denial if {
	job := input.trigger_timing.job
	declared := input.trigger_timing.declared
	job.max_concurrent_runs != declared.max_concurrent_runs
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} does not allow exactly {declared.max_concurrent_runs} concurrent run",
	}
}

# METADATA
# title: The job queues a run that finds it busy
# custom:
#   code: ERR_TRIGGER_TIMING_QUEUE
deny contains denial if {
	job := input.trigger_timing.job
	job != null
	job.queue_enabled != true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} does not queue a run that finds it busy",
	}
}

# METADATA
# title: A target that runs unattended unpauses the schedule (F.276)
# custom:
#   code: ERR_TRIGGER_TIMING_PAUSE
deny contains denial if {
	job := input.trigger_timing.job
	job != null
	some target in unattended_targets
	object.get(job.targets, target, null) != "UNPAUSED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} is not unpaused on {target}",
	}
}

# METADATA
# title: Every other target keeps the schedule paused (F.276)
# custom:
#   code: ERR_TRIGGER_TIMING_PAUSE
deny contains denial if {
	job := input.trigger_timing.job
	job != null
	some target, status in job.targets
	not target in unattended_targets
	status != "PAUSED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{job.job} is not paused on {target}",
	}
}
