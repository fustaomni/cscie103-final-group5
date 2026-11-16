# METADATA
# title: centralization survey
# description: Every declared sibling is read and measured from the hub, both ways (D.305).
package runs.centralization_survey

import rego.v1

# METADATA
# title: The survey is supplied, never assumed
# custom:
#   code: ERR_CENTRALIZATION_SURVEY_INPUT_MISSING
deny contains denial if {
	not input.centralization_survey
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no survey input: an absent survey would read as no sibling to measure",
	}
}

# METADATA
# title: At least one sibling is declared
# custom:
#   code: ERR_CENTRALIZATION_SURVEY_EMPTY
deny contains denial if {
	input.centralization_survey.hub
	count(input.centralization_survey.declared) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/siblings.toml declares no sibling, so nothing was measured",
	}
}

# METADATA
# title: Every declared sibling can be read
# custom:
#   code: ERR_CENTRALIZATION_SURVEY_UNREADABLE
deny contains denial if {
	some name in input.centralization_survey.unreadable
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} is declared in contracts/siblings.toml but has no mise.toml there",
	}
}

# METADATA
# title: Every sibling's answers file names its template commit
# custom:
#   code: ERR_CENTRALIZATION_SURVEY_ANSWERS_UNREADABLE
deny contains denial if {
	some name in input.centralization_survey.unanswered
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} has a .copier-answers.yml that names no template commit",
	}
}

# METADATA
# title: Every capability a sibling has and the hub lacks is accounted for in its ledger
# custom:
#   code: ERR_CENTRALIZATION_SURVEY_UNACCOUNTED
deny contains denial if {
	some sibling in input.centralization_survey.siblings
	some capability in sibling.unaccounted
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{sibling.name}: {capability} is named by no entry in its ledger",
	}
}
