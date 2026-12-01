# policies/runs/workspace_members/workspace_members.rego

# METADATA
# title: Workspace members policy
# description: A teammate joins by the email they sign in with, through the team group alone.
# entrypoint: true
package runs.workspace_members

# An ACTION policy (D.511): workspace:members proposes users, memberships and grants from the
# declared list, and this refuses a teammate named by anything but an email address.

import rego.v1

# METADATA
# title: A teammate is named by an email address
# description: A workspace user is the email it signs in with; any other name is nobody's login.
# custom:
#   code: ERR_WORKSPACE_MEMBERS_NOT_AN_EMAIL
deny contains denial if {
	some email in array.concat(input.workspace_members.additions, input.workspace_members.memberships)
	not contains(email, "@")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{email} is not an email address a teammate signs in with",
	}
}

# METADATA
# title: The workspace:members request is present
# description: Without it the rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_WORKSPACE_MEMBERS_INPUT_MISSING
deny contains denial if {
	not input.workspace_members
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no workspace_members request was supplied, so no rule judged the list",
	}
}
