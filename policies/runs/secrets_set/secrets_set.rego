# policies/runs/secrets_set/secrets_set.rego

# METADATA
# title: secrets_set
# description: A repository secret is stored only under a declared name, and only with a value.
package runs.secrets_set

import rego.v1

request := input.secrets_set

# METADATA
# title: The secrets:set request is supplied, never assumed
# custom:
#   code: ERR_SECRETS_SET_INPUT_MISSING
deny contains denial if {
	not input.secrets_set
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no secrets_set input: an absent request would read as any name allowed",
	}
}

# METADATA
# title: A secret is stored only under a name contracts/secrets.toml declares
# custom:
#   code: ERR_SECRETS_SET_UNDECLARED
deny contains denial if {
	not request.name in request.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not a name contracts/secrets.toml declares", [request.name]),
	}
}

# METADATA
# title: A secret is stored only with a value
# custom:
#   code: ERR_SECRETS_SET_VALUE_EMPTY
deny contains denial if {
	request.value_chars == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no value arrived on stdin",
	}
}
