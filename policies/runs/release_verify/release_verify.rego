# policies/runs/release_verify/release_verify.rego

# METADATA
# title: release_verify
# description: A release re-run from its tag is verified only when every step and check holds.
package runs.release_verify

import rego.v1

# METADATA
# title: The verification evidence is supplied, never assumed
# custom:
#   code: ERR_VERIFY_INPUT_MISSING
deny contains denial if {
	not input.verify
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no verify input: an absent re-run would read as a release verified",
	}
}

# METADATA
# title: A tag that names no commit is resolved before anything is touched
# custom:
#   code: ERR_VERIFY_TAG_UNRESOLVED
deny contains denial if {
	input.verify.resolved == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the tag {input.verify.tag} names no commit here",
	}
}

# METADATA
# title: Every step of the re-run completed
# custom:
#   code: ERR_VERIFY_STEP_FAILED
deny contains denial if {
	input.verify.ran == true
	input.verify.failed_step != ""
	not input.verify.failed_step in {"job", "record"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the {input.verify.failed_step} step failed: {input.verify.detail}",
	}
}

# METADATA
# title: The job verified is one the tag's bundle declares
# custom:
#   code: ERR_VERIFY_JOB_UNDECLARED
deny contains denial if {
	input.verify.failed_step == "job"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the tag's bundle declares no job {input.verify.job}; it declares {input.verify.detail}",
	}
}

# METADATA
# title: A release records the run it shipped
# custom:
#   code: ERR_VERIFY_RUN_UNRECORDED
deny contains denial if {
	input.verify.failed_step == "record"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the tag {input.verify.tag} records no Job run line, so no run can be re-read",
	}
}

# METADATA
# title: The run Databricks reports ended in success
# custom:
#   code: ERR_VERIFY_RUN_FAILED
deny contains denial if {
	input.verify.ran == true
	input.verify.failed_step == ""
	input.verify.result_state != "SUCCESS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"run {input.verify.run_id} ended {input.verify.result_state}, not SUCCESS",
	}
}

# METADATA
# title: The run's export holds exactly one notebook
# custom:
#   code: ERR_VERIFY_EXPORT_AMBIGUOUS
deny contains denial if {
	input.verify.ran == true
	input.verify.failed_step == ""
	input.verify.result_state == "SUCCESS"
	input.verify.notebook_views != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the export holds {input.verify.notebook_views} notebook views, not one",
	}
}

# METADATA
# title: The run's export is large enough to hold outputs
# custom:
#   code: ERR_VERIFY_EXPORT_EMPTY
deny contains denial if {
	input.verify.ran == true
	input.verify.failed_step == ""
	input.verify.result_state == "SUCCESS"
	input.verify.notebook_views == 1
	input.verify.export_bytes < input.verify.minimum_bytes
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the export is {input.verify.export_bytes} bytes, too few to hold outputs",
	}
}
