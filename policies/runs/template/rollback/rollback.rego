# policies/runs/template/rollback/rollback.rego

# METADATA
# title: template_rollback
# description: A project an earlier template update left half-updated goes back to its last commit.
package runs.template.rollback

import rego.v1

# METADATA
# title: The rollback request is supplied, never assumed
# custom:
#   code: ERR_TEMPLATE_ROLLBACK_INPUT_MISSING
deny contains denial if {
	not input.template_rollback
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no template_rollback input: an absent request would read as a rollback allowed",
	}
}

# METADATA
# title: The project to roll back is a git repository
# custom:
#   code: ERR_TEMPLATE_ROLLBACK_NOT_A_REPOSITORY
deny contains denial if {
	input.template_rollback.repository == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_rollback.project} is not a git repository",
	}
}

# METADATA
# title: The rollback happens on a feature branch
# custom:
#   code: ERR_TEMPLATE_ROLLBACK_NOT_FEATURE
deny contains denial if {
	input.template_rollback.repository == true
	not startswith(input.template_rollback.branch, "feature/")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_rollback.branch} is not a feature branch",
	}
}

# METADATA
# title: The uncommitted work is a template update
# custom:
#   code: ERR_TEMPLATE_ROLLBACK_NOT_AN_UPDATE
deny contains denial if {
	input.template_rollback.repository == true
	input.template_rollback.answers_changed == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_rollback.project} has no update to undo: its answers match HEAD",
	}
}
