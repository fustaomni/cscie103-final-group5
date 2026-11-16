# policies/runs/template/update/update.rego

# METADATA
# title: template_update
# description: A generated project takes a template commit only pinned, clean, on a feature branch.
package runs.template.update

import rego.v1

# METADATA
# title: The update request is supplied, never assumed
# custom:
#   code: ERR_TEMPLATE_UPDATE_INPUT_MISSING
deny contains denial if {
	not input.template_update
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no template_update input: an absent request would read as an update allowed",
	}
}

# METADATA
# title: The template ref is a full commit sha
# custom:
#   code: ERR_TEMPLATE_UPDATE_REF_UNPINNED
deny contains denial if {
	not regex.match(`^[0-9a-f]{40}$`, input.template_update.ref)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_update.ref} is not a full commit sha, so Copier would choose",
	}
}

# METADATA
# title: The project is a git repository
# custom:
#   code: ERR_TEMPLATE_UPDATE_NOT_A_REPOSITORY
deny contains denial if {
	input.template_update.repository == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_update.project} is not a git repository",
	}
}

# METADATA
# title: The project's working tree is clean
# custom:
#   code: ERR_TEMPLATE_UPDATE_DIRTY
deny contains denial if {
	input.template_update.repository == true
	input.template_update.clean == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_update.project} has uncommitted changes an update would mix in",
	}
}

# METADATA
# title: The update lands on a feature branch
# custom:
#   code: ERR_TEMPLATE_UPDATE_NOT_FEATURE
deny contains denial if {
	input.template_update.repository == true
	not startswith(input.template_update.branch, "feature/")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_update.branch} is not a feature branch",
	}
}

# METADATA
# title: The project was generated from the template
# custom:
#   code: ERR_TEMPLATE_UPDATE_UNGENERATED
deny contains denial if {
	input.template_update.generated == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the project's answers name no template commit and source; adopt it first",
	}
}

# METADATA
# title: The update names a plan step
# custom:
#   code: ERR_TEMPLATE_UPDATE_STEP_INVALID
deny contains denial if {
	not regex.match(`^[A-Z][A-Z0-9]*[.][0-9]+$`, input.template_update.step)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_update.step} is not a plan step id",
	}
}
