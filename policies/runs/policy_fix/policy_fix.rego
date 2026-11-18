# policies/runs/policy_fix/policy_fix.rego

# METADATA
# title: policy_fix
# description: Regal's fixer ran to completion over the paths named, or nothing is reported fixed.
package runs.policy_fix

import rego.v1

# METADATA
# title: The fix run is supplied, never assumed
# custom:
#   code: ERR_POLICY_FIX_INPUT_MISSING
deny contains denial if {
	not input.policy_fix
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no policy_fix input: an absent run would read as nothing to fix",
	}
}

# METADATA
# title: regal fix completed
# custom:
#   code: ERR_POLICY_FIX_FAILED
deny contains denial if {
	input.policy_fix.exit_code != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"regal fix exited {input.policy_fix.exit_code}: {input.policy_fix.output}",
	}
}
