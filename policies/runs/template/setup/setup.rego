# policies/runs/template/setup/setup.rego

# METADATA
# title: Template first-setup policy
# description: Only a generated, published repository outside the source takes its first setup.
# entrypoint: true
package runs.template.setup

# An ACTION policy (D.487): template:setup builds the request and asks in the same call,
# so every rule first requires it, and the repository gate, which supplies none, is silent.

import rego.v1

# METADATA
# title: The destination was generated
# description: Without .copier-answers.yml it is not a generated project.
# custom:
#   code: ERR_SETUP_NOT_GENERATED
deny contains denial if {
	input.template_setup
	not input.template_setup.answers_present
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s holds no .copier-answers.yml", [input.template_setup.destination]),
	}
}

# METADATA
# title: The destination is a git repository
# description: template:init makes it one (D.58); setup installs hooks into it.
# custom:
#   code: ERR_SETUP_NOT_A_REPOSITORY
deny contains denial if {
	input.template_setup
	not input.template_setup.is_repository
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not a git repository", [input.template_setup.destination]),
	}
}

# METADATA
# title: The destination is outside the source
# description: The source sets itself up with its own setup, never through this task.
# custom:
#   code: ERR_SETUP_INSIDE_SOURCE
deny contains denial if {
	input.template_setup.inside_source
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is inside the source repository", [input.template_setup.destination]),
	}
}

# METADATA
# title: The destination is published
# description: Setup installs hooks, and publishing refuses installed hooks (D.62), so publish first.
# custom:
#   code: ERR_SETUP_UNPUBLISHED
deny contains denial if {
	input.template_setup
	not input.template_setup.has_origin
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has no origin: publish before setup", [input.template_setup.destination]),
	}
}

# METADATA
# title: The destination is not yet set up
# description: Installed hooks mean its first setup already ran; later ones are its own.
# custom:
#   code: ERR_SETUP_ALREADY_SET_UP
deny contains denial if {
	input.template_setup.hooks_installed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has hooks installed: its first setup already ran", [input.template_setup.destination]),
	}
}

# METADATA
# title: The template:setup request is present
# description: Without it every rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_SETUP_INPUT_MISSING
deny contains denial if {
	not input.template_setup
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no template_setup was supplied, so no rule judged the request",
	}
}
