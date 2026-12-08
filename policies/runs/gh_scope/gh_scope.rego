# policies/runs/gh_scope/gh_scope.rego

# METADATA
# title: gh token scope policy
# description: A gh token scope changes only when contracts/gh-scopes.toml declares it (D.674).
package runs.gh_scope

import rego.v1

request := input.gh_scope

# METADATA
# title: The scope change must be observed
# custom:
#   code: ERR_GH_SCOPE_INPUT_MISSING
deny contains denial if {
	not request.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the scope change was not observed",
	}
}

# METADATA
# title: Only a declared scope changes
# custom:
#   code: ERR_GH_SCOPE_UNDECLARED
deny contains denial if {
	request.contract
	not request.scope in request.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.scope} is not declared in contracts/gh-scopes.toml",
	}
}
