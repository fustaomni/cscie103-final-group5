# METADATA
# title: bootstrap
# description: A bootstrap is finished only when every step it ran succeeded (D.357).
package runs.bootstrap

import rego.v1

# METADATA
# title: The bootstrap run is supplied, never assumed
# custom:
#   code: ERR_BOOTSTRAP_INPUT_MISSING
deny contains denial if {
	not input.bootstrap
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bootstrap input: an absent run would read as nothing to refuse",
	}
}

# METADATA
# title: Every step succeeded
# custom:
#   code: ERR_BOOTSTRAP_STEP_FAILED
deny contains denial if {
	some step in input.bootstrap.steps
	step.exit_code != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s failed (exit %d); the steps after it did not run", [step.task, step.exit_code]),
	}
}
