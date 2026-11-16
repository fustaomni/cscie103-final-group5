# METADATA
# title: env_describe
# description: The environment is described only from an observation, never assumed.
package runs.env_describe

import rego.v1

# METADATA
# title: The environment observation is supplied, never assumed
# custom:
#   code: ERR_ENV_DESCRIBE_INPUT_MISSING
deny contains denial if {
	not input.env_describe
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no env_describe input: an absent observation would read as nothing set",
	}
}
