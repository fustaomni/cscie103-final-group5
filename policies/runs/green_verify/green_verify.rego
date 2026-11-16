# METADATA
# title: green_verify
# description: A GREEN run is judged only on the scope, targets and proofs it declares.
package runs.green_verify

import rego.v1

# METADATA
# title: The GREEN request is supplied, never assumed
# custom:
#   code: ERR_GREEN_INPUT_MISSING
deny contains denial if {
	not input.green_verify
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no green_verify input: an absent request would read as nothing to refuse",
	}
}
