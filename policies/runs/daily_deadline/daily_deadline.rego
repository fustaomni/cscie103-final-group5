# policies/runs/daily_deadline/daily_deadline.rego
# The daily job ends by its publication deadline and declares every run status (F.33, OPS-003).
package runs.daily_deadline

import rego.v1

required_statuses := {"ON_TIME", "LATE", "MISSED", "TIMED_OUT"}

has_timeout(d) if {
	is_number(d.timeout_seconds)
	d.timeout_seconds > 0
}

# METADATA
# title: The deadline names a job the bundle declares
# custom:
#   code: ERR_DAILY_DEADLINE_JOB
deny contains denial if {
	d := input.daily_deadline
	not d.present
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the bundle declares no job {d.job}",
	}
}

# METADATA
# title: The job is scheduled in the declared zone
# custom:
#   code: ERR_DAILY_DEADLINE_ZONE
deny contains denial if {
	d := input.daily_deadline
	d.present
	d.bundle_timezone != d.timezone_id
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{d.job} is not scheduled in {d.timezone_id}",
	}
}

# METADATA
# title: The job starts at one fixed minute of the day
# custom:
#   code: ERR_DAILY_DEADLINE_START
deny contains denial if {
	d := input.daily_deadline
	d.present
	d.start_minute == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{d.job} has no fixed daily start",
	}
}

# METADATA
# title: The job states a timeout
# custom:
#   code: ERR_DAILY_DEADLINE_TIMEOUT
deny contains denial if {
	d := input.daily_deadline
	d.present
	not has_timeout(d)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{d.job} states no job timeout",
	}
}

# METADATA
# title: A run that times out still ends by the deadline
# custom:
#   code: ERR_DAILY_DEADLINE_OVERRUN
deny contains denial if {
	d := input.daily_deadline
	d.present
	is_number(d.start_minute)
	has_timeout(d)
	(d.start_minute * 60) + d.timeout_seconds > d.deadline_minute * 60
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{d.job} can still be running after its deadline",
	}
}

# METADATA
# title: The deadline declares every run status
# custom:
#   code: ERR_DAILY_DEADLINE_STATUSES
deny contains denial if {
	d := input.daily_deadline
	some s in required_statuses
	not s in d.statuses
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the deadline declares no status {s}",
	}
}
