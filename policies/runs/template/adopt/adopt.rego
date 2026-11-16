# policies/runs/template/adopt/adopt.rego

# METADATA
# title: template_adopt
# description: A sibling is adopted only pinned, clean, on a feature branch, and never twice.
package runs.template.adopt

import rego.v1

# METADATA
# title: The adoption request is supplied, never assumed
# custom:
#   code: ERR_TEMPLATE_ADOPT_INPUT_MISSING
deny contains denial if {
	not input.template_adopt
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no template_adopt input: an absent request would read as an adoption allowed",
	}
}

# METADATA
# title: The template ref is a full commit sha
# custom:
#   code: ERR_TEMPLATE_ADOPT_REF_UNPINNED
deny contains denial if {
	not regex.match(`^[0-9a-f]{40}$`, input.template_adopt.ref)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_adopt.ref} is not a full commit sha, so Copier would choose",
	}
}

# METADATA
# title: The sibling is a git repository
# custom:
#   code: ERR_TEMPLATE_ADOPT_NOT_A_REPOSITORY
deny contains denial if {
	input.template_adopt.repository == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_adopt.sibling} is not a git repository",
	}
}

# METADATA
# title: The sibling's working tree is clean
# custom:
#   code: ERR_TEMPLATE_ADOPT_DIRTY
deny contains denial if {
	input.template_adopt.repository == true
	input.template_adopt.clean == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_adopt.sibling} has uncommitted changes an adoption would mix in",
	}
}

# METADATA
# title: The adoption lands on a feature branch
# custom:
#   code: ERR_TEMPLATE_ADOPT_NOT_FEATURE
deny contains denial if {
	input.template_adopt.repository == true
	not startswith(input.template_adopt.branch, "feature/")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_adopt.branch} is not a feature branch",
	}
}

# METADATA
# title: A sibling is adopted once; one already generated moves with template:update
# custom:
#   code: ERR_TEMPLATE_ADOPT_GENERATED
deny contains denial if {
	input.template_adopt.generated == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the sibling already has template answers; template:update moves it forward",
	}
}

# METADATA
# title: The adoption names a plan step
# custom:
#   code: ERR_TEMPLATE_ADOPT_STEP_INVALID
deny contains denial if {
	not regex.match(`^[A-Z][A-Z0-9]*[.][0-9]+$`, input.template_adopt.step)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_adopt.step} is not a plan step id",
	}
}
