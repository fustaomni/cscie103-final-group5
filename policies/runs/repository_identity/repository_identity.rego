# policies/runs/repository_identity/repository_identity.rego

# METADATA
# title: Repository identity
# description: A mutation runs only in the repository the project declares (D.160).
package runs.repository_identity

import rego.v1

identity := input.repository_identity

# METADATA
# title: The repository identity must be observed
# custom:
#   code: ERR_REPOSITORY_IDENTITY_INPUT_MISSING
deny contains denial if {
	not identity.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the repository identity was not observed",
	}
}

# METADATA
# title: The checkout has an origin
# custom:
#   code: ERR_REPOSITORY_IDENTITY_UNOBSERVED
deny contains denial if {
	identity.contract
	identity.observed == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin names no repository, so this checkout cannot be the declared one",
	}
}

# METADATA
# title: Origin is the declared repository
# custom:
#   code: ERR_REPOSITORY_IDENTITY_MISMATCH
deny contains denial if {
	identity.contract
	identity.observed != ""
	identity.observed != identity.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"origin is {identity.observed}, but the project declares {identity.declared}",
	}
}
