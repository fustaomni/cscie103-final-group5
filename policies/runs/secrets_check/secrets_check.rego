# policies/runs/secrets_check/secrets_check.rego
# Every secret deploy.yml references is set on the repository or its environment (F.165).
package runs.secrets_check

import rego.v1

# GitHub creates GITHUB_TOKEN for every job; no level ever lists it.
given := {"GITHUB_TOKEN"}

# METADATA
# title: Every secret deploy.yml references is set on a level its deploy job reads
# custom:
#   code: ERR_SECRETS_CHECK_UNSET
deny contains denial if {
	env := input.secrets_check.environment_name
	some name in input.secrets_check.referenced
	not name in given
	not name in input.secrets_check.repository
	not name in input.secrets_check.environment
	said := $"deploy.yml references {name}, set on neither the repository nor environment {env}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: secrets:check is judged only over an observed request
# custom:
#   code: ERR_SECRETS_CHECK_INPUT_MISSING
deny contains denial if {
	not input.secrets_check
	said := "secrets:check was judged without the names deploy.yml references"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
