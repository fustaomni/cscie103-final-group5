# METADATA
# title: provenance_adapt
# description: An adaptation is planned only as a spec saved where evidence lives.
package runs.provenance_adapt

import rego.v1

# METADATA
# title: The adaptation request is supplied, never assumed
# custom:
#   code: ERR_ADAPT_INPUT_MISSING
deny contains denial if {
	not input.provenance_adapt
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no provenance_adapt input: an absent request would read as nothing to refuse",
	}
}

# METADATA
# title: A planned spec is saved under .artifacts
# custom:
#   code: ERR_ADAPT_OUT_OUTSIDE_ARTIFACTS
deny contains denial if {
	input.provenance_adapt.out_root != ".artifacts"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.provenance_adapt.out}: a planned spec is written only under .artifacts",
	}
}
