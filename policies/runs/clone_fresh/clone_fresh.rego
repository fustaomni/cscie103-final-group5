# policies/runs/clone_fresh/clone_fresh.rego

# METADATA
# title: Fresh clone policy
# description: A fresh clone goes only into a new directory, from an origin that is not an option.
package runs.clone_fresh

import rego.v1

request := input.clone_fresh

# METADATA
# title: The clone request must be observed
# custom:
#   code: ERR_CLONE_FRESH_INPUT_MISSING
deny contains denial if {
	not request.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the clone request was not observed",
	}
}

# METADATA
# title: A fresh clone never reuses a directory that already exists
# custom:
#   code: ERR_CLONE_FRESH_DESTINATION_EXISTS
deny contains denial if {
	request.into_exists
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.into} already exists; a fresh clone goes only into a new directory",
	}
}

# METADATA
# title: Neither the origin nor the destination reaches git as an option
# custom:
#   code: ERR_CLONE_FRESH_OPTION_SHAPED
deny contains denial if {
	some value in [request.origin, request.into]
	startswith(value, "-")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{value} begins with a dash, so git would read it as an option",
	}
}
