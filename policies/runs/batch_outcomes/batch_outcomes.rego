# policies/runs/batch_outcomes/batch_outcomes.rego
# Six outcomes, each with its own values, never one combined success (F.41).
package runs.batch_outcomes

import rego.v1

# METADATA
# title: A batch reports six separate outcomes
# custom:
#   code: ERR_BATCH_OUTCOMES_FIELDS
deny contains denial if {
	m := input.batch_outcomes
	m.outcomes != ["data_correctness", "publication", "security", "refresh", "job_run", "rubric"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch reports six separate outcomes",
	}
}

# METADATA
# title: Data correctness is PASSED or FAILED
# custom:
#   code: ERR_BATCH_OUTCOMES_DATA
deny contains denial if {
	m := input.batch_outcomes
	m.data_correctness != ["PASSED", "FAILED"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "data correctness is PASSED or FAILED",
	}
}

# METADATA
# title: Publication is PUBLISHED or REJECTED
# custom:
#   code: ERR_BATCH_OUTCOMES_PUBLICATION
deny contains denial if {
	m := input.batch_outcomes
	m.publication != ["PUBLISHED", "REJECTED"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "publication is PUBLISHED or REJECTED",
	}
}

# METADATA
# title: Security is auto-verified, manual-verified, incomplete or on hold
# custom:
#   code: ERR_BATCH_OUTCOMES_SECURITY
deny contains denial if {
	m := input.batch_outcomes
	m.security != ["AUTO_VERIFIED", "MANUAL_VERIFIED", "INCOMPLETE", "HOLD"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "security is auto-verified, manual-verified, incomplete or on hold",
	}
}

# METADATA
# title: Refresh is REFRESHED, STALE or FAILED
# custom:
#   code: ERR_BATCH_OUTCOMES_REFRESH
deny contains denial if {
	m := input.batch_outcomes
	m.refresh != ["REFRESHED", "STALE", "FAILED"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "refresh is REFRESHED, STALE or FAILED",
	}
}

# METADATA
# title: A job run is SUCCEEDED, FAILED or TIMED_OUT
# custom:
#   code: ERR_BATCH_OUTCOMES_JOB_RUN
deny contains denial if {
	m := input.batch_outcomes
	m.job_run != ["SUCCEEDED", "FAILED", "TIMED_OUT"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a job run is SUCCEEDED, FAILED or TIMED_OUT",
	}
}

# METADATA
# title: The rubric is COMPLETE, PARTIAL, NOT_MET or PENDING
# custom:
#   code: ERR_BATCH_OUTCOMES_RUBRIC
deny contains denial if {
	m := input.batch_outcomes
	m.rubric != ["COMPLETE", "PARTIAL", "NOT_MET", "PENDING"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the rubric is COMPLETE, PARTIAL, NOT_MET or PENDING",
	}
}

# METADATA
# title: A batch never reports one combined success
# custom:
#   code: ERR_BATCH_OUTCOMES_COMBINED
deny contains denial if {
	m := input.batch_outcomes
	m.combined != "NEVER_ONE_SUCCESS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch never reports one combined success",
	}
}

# METADATA
# title: Publication never implies security passed
# custom:
#   code: ERR_BATCH_OUTCOMES_IMPLIES
deny contains denial if {
	m := input.batch_outcomes
	m.published_implies_security != "NEVER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "publication never implies security passed",
	}
}
