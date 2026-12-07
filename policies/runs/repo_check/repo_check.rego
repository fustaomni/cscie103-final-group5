# METADATA
# title: repo_check
# description: The repository's merge settings are what the declared contract says, as GitHub reports.
package runs.repo_check

import rego.v1

# METADATA
# title: The settings observation is supplied, never assumed
# custom:
#   code: ERR_REPO_CHECK_INPUT_MISSING
deny contains denial if {
	not input.repo_check
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no repo_check input: an absent observation would read as nothing to refuse",
	}
}

# METADATA
# title: Every merge setting GitHub shows is the declared value
# custom:
#   code: ERR_REPO_CHECK_SETTING_DIFFERS
deny contains denial if {
	some name, expected in input.repo_check.declared
	actual := input.repo_check.observed[name]
	actual != null
	actual != expected
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} is {actual} but the declared policy requires {expected}",
	}
}

# METADATA
# title: Production deploys from main alone
# custom:
#   code: ERR_REPO_CHECK_PRODUCTION_REFS
deny contains denial if {
	production := input.repo_check.production
	production != null
	not main_alone(production)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("production deploys from %s refs %v, not from main alone", [production.mode, production.refs]),
	}
}

main_alone(production) if {
	production.mode == "custom"
	production.refs == ["branch:main"]
}
