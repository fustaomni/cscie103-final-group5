# policies/runs/refresh_verdict/refresh_verdict.rego
# Daily refresh versus recovery verdict, never folded (D.30, BI-006).
package runs.refresh_verdict

import rego.v1

# METADATA
# title: Daily refresh and recovery are two verdicts, never folded
# custom:
#   code: ERR_REFRESH_VERDICT_FOLDED
deny contains denial if {
	v := input.refresh_verdict
	v.verdicts != "DAILY_REFRESH_AND_RECOVERY_NEVER_FOLDED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "daily refresh and recovery are two verdicts, never folded",
	}
}

# METADATA
# title: On time means both viewers are fresh by the 11:30 PM refresh
# custom:
#   code: ERR_REFRESH_VERDICT_ON_TIME
deny contains denial if {
	v := input.refresh_verdict
	v.on_time != "BOTH_VIEWERS_FRESH_BY_THE_2330_REFRESH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "on time means both viewers are fresh by the 11:30 PM refresh",
	}
}

# METADATA
# title: A late viewer is recovered only by a successful 06:30 catch-up
# custom:
#   code: ERR_REFRESH_VERDICT_CATCH_UP
deny contains denial if {
	v := input.refresh_verdict
	v.late_recovery != "ONLY_AFTER_A_SUCCESSFUL_0630_CATCH_UP"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a late viewer is recovered only by a successful 06:30 catch-up",
	}
}

# METADATA
# title: A schedule is only an attempt, never evidence of a refresh
# custom:
#   code: ERR_REFRESH_VERDICT_ATTEMPT
deny contains denial if {
	v := input.refresh_verdict
	v.schedule != "AN_ATTEMPT_NOT_EVIDENCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a schedule is only an attempt, never evidence of a refresh",
	}
}

# METADATA
# title: published_at and the deadlines are never rewritten
# custom:
#   code: ERR_REFRESH_VERDICT_REWRITTEN
deny contains denial if {
	v := input.refresh_verdict
	v.timestamps != "NEVER_REWRITTEN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "published_at and the deadlines are never rewritten",
	}
}

# METADATA
# title: The BI item passes only with data, security and refresh on three unattended runs
# custom:
#   code: ERR_REFRESH_VERDICT_ACCEPTANCE
deny contains denial if {
	v := input.refresh_verdict
	v.acceptance != "DATA_SECURITY_AND_REFRESH_ON_THREE_UNATTENDED_RUNS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the BI item passes only with data, security and refresh on three unattended runs",
	}
}
