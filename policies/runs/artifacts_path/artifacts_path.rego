# METADATA
# title: artifacts_path
# description: The evidence folder is named only from git's own answer, never guessed.
package runs.artifacts_path

import rego.v1

# METADATA
# title: The observation is supplied, never assumed
# custom:
#   code: ERR_ARTIFACTS_PATH_INPUT_MISSING
deny contains denial if {
	not input.artifacts_path
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no artifacts_path input: an absent observation would read as nothing to refuse",
	}
}

# METADATA
# title: A bare main repository has no working tree to hold evidence
# custom:
#   code: ERR_ARTIFACTS_PATH_BARE
deny contains denial if {
	input.artifacts_path.answer == "bare"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the main repository at {input.artifacts_path.path} is bare; it has no working tree",
	}
}

# METADATA
# title: git could not name the main checkout, so no folder is guessed
# custom:
#   code: ERR_ARTIFACTS_PATH_UNANSWERED
deny contains denial if {
	input.artifacts_path.answer == "failure"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"git could not name the main checkout: {input.artifacts_path.detail}",
	}
}
