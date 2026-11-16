# METADATA
# title: red_verify
# description: A RED run names its proofs as file and test, so the report can judge each one.
package runs.red_verify

import rego.v1

# METADATA
# title: The RED request is supplied, never assumed
# custom:
#   code: ERR_RED_INPUT_MISSING
deny contains denial if {
	not input.red_verify
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no red_verify input: an absent request would read as nothing to refuse",
	}
}

# METADATA
# title: Every named proof names its test
# custom:
#   code: ERR_RED_NODE_UNNAMED
deny contains denial if {
	some node in input.red_verify.nodes
	not contains(node, "::")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{node} names no test: a proof is named as <file.py>::<test>",
	}
}
