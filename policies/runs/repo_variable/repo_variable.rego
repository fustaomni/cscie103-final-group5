# policies/runs/repo_variable/repo_variable.rego
# F.185: only a declared, non-reserved Actions variable with a value is set.
package runs.repo_variable

import rego.v1

# METADATA
# title: variable undeclared
# description: the name is not in contracts/repo-variables.toml.
# custom:
#   code: ERR_REPO_VARIABLE_UNDECLARED
deny contains denial if {
	not input.repo_variable.name in input.repo_variable.declared
	said := sprintf("%s is not declared in contracts/repo-variables.toml", [input.repo_variable.name])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: variable name reserved
# description: GitHub reserves the GITHUB_ prefix.
# custom:
#   code: ERR_REPO_VARIABLE_RESERVED
deny contains denial if {
	startswith(input.repo_variable.name, "GITHUB_")
	said := sprintf("%s uses the GITHUB_ prefix, which GitHub reserves", [input.repo_variable.name])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: variable value empty
# description: an empty value would leave the variable unset in effect.
# custom:
#   code: ERR_REPO_VARIABLE_EMPTY
deny contains denial if {
	input.repo_variable.value_given == false
	said := sprintf("%s was given an empty value", [input.repo_variable.name])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
