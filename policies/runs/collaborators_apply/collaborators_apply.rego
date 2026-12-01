# policies/runs/collaborators_apply/collaborators_apply.rego

# METADATA
# title: Collaborators policy
# description: A declared outside collaborator holds pull, triage or push, never more.
# entrypoint: true
package runs.collaborators_apply

# An ACTION policy (D.510): collaborators:apply proposes invitations from the declared list,
# and this refuses any list that would give a classmate admin or maintain.

import rego.v1

# METADATA
# title: A classmate holds pull, triage or push at most
# description: Admin and maintain change settings, rulesets and access; least privilege stops at push.
# custom:
#   code: ERR_COLLABORATORS_PERMISSION_TOO_HIGH
deny contains denial if {
	some collaborator in input.collaborators_apply.declared
	collaborator.permission in {"admin", "maintain"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(
			"%s is declared %s; a classmate holds pull, triage or push at most",
			[collaborator.github, collaborator.permission],
		),
	}
}

# METADATA
# title: The collaborators:apply request is present
# description: Without it the rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_COLLABORATORS_INPUT_MISSING
deny contains denial if {
	not input.collaborators_apply
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no collaborators_apply request was supplied, so no rule judged the list",
	}
}
