# policies/runs/end_of_options/end_of_options.rego

# METADATA
# title: End-of-options policy
# description: Every git call ends options before a value its caller supplied (D.267).
package runs.end_of_options

import rego.v1

inventory := input.end_of_options

# METADATA
# title: The git calls must be observed
# custom:
#   code: ERR_END_OF_OPTIONS_INPUT_MISSING
deny contains denial if {
	not inventory.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the git calls were not observed",
	}
}

# METADATA
# title: Something must have been scanned
# custom:
#   code: ERR_END_OF_OPTIONS_NOTHING_SCANNED
deny contains denial if {
	inventory.contract
	inventory.files_scanned == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no script was scanned, so no git call could be judged",
	}
}

# METADATA
# title: Options must end before every caller value
# custom:
#   code: ERR_END_OF_OPTIONS_MISSING
deny contains denial if {
	some call in inventory.calls
	not call.options_ended
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": concat(" ", [call.path, call.function, call.parameter, "reaches git as an option"]),
	}
}
