# METADATA
# title: auth_describe
# description: The CLI's authentication is reported as healthy only once it has succeeded.
package runs.auth_describe

import rego.v1

# METADATA
# title: The description is supplied, never assumed
# custom:
#   code: ERR_AUTH_DESCRIBE_INPUT_MISSING
deny contains denial if {
	not input.auth_describe
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no auth_describe input: an absent description would read as authenticated",
	}
}

# METADATA
# title: The CLI authenticated
# custom:
#   code: ERR_AUTH_DESCRIBE_UNAUTHENTICATED
deny contains denial if {
	status := input.auth_describe.cli_status
	status != "success"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the CLI reports {status}, not success: run it by hand to read its error",
	}
}
