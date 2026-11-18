# policies/runs/plan_read/plan_read.rego

# METADATA
# title: Plan read-back policy
# description: A step is read only from GitHub's plan, by a trusted gh, verified against its blob.
# entrypoint: true
package runs.plan_read

# An ACTION policy (D.505): plan:read observes each stage only when the stage before it
# succeeded, so each rule fires for the first stage that failed and for no later one.

import rego.v1

# METADATA
# title: gh meets its floor
# description: A gh older than the one this platform pins is not trusted to read the plan.
# custom:
#   code: ERR_PLAN_READ_GH_BELOW_FLOOR
deny contains denial if {
	input.plan_read
	not input.plan_read.gh_meets_floor
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("gh '%s' is below the pinned %s", [input.plan_read.gh_version, input.plan_read.gh_floor]),
	}
}

# METADATA
# title: GitHub answered for the plan
# description: A remote that does not answer is refused, never replaced by the checkout's plan.
# custom:
#   code: ERR_PLAN_READ_REMOTE_UNREACHABLE
deny contains denial if {
	input.plan_read.gh_meets_floor
	not input.plan_read.reachable
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s did not return its plan at %s", [input.plan_read.repository, input.plan_read.ref]),
	}
}

# METADATA
# title: The plan hashes to its blob
# description: Bytes whose Git blob hash is not the sha GitHub named are not the plan.
# custom:
#   code: ERR_PLAN_READ_BLOB_MISMATCH
deny contains denial if {
	input.plan_read.reachable
	not input.plan_read.blob_matches
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the plan returned does not hash to its blob %s", [input.plan_read.blob_sha]),
	}
}

# METADATA
# title: The step is in GitHub's plan
# description: A step the remote plan does not hold is refused by name.
# custom:
#   code: ERR_PLAN_READ_STEP_UNKNOWN
deny contains denial if {
	input.plan_read.blob_matches
	not input.plan_read.step_found
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not a step in the plan of %s at %s", [
			input.plan_read.step_id,
			input.plan_read.repository,
			input.plan_read.ref,
		]),
	}
}

# METADATA
# title: The plan:read evidence is present
# description: Without it every rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_PLAN_READ_INPUT_MISSING
deny contains denial if {
	not input.plan_read
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no plan_read evidence was supplied, so no rule judged the read",
	}
}
