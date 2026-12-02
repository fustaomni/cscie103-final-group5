# policies/runs/group/group.rego
# The coordinator and every member's role are recorded (G.4), decided over group/v1.
package runs.group

import rego.v1

g := input.group

declared := {role | some role in g.roles}

required_agreement := {"channel", "group-information-form"}

# METADATA
# title: The coordinator is one of the declared roles
# custom:
#   code: ERR_GROUP_COORDINATOR
deny contains denial if {
	not g.coordinator in declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the coordinator is one of the declared roles",
	}
}

# METADATA
# title: The coordinator's backup is another declared role
# custom:
#   code: ERR_GROUP_BACKUP
deny contains denial if {
	not backup_held
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the coordinator's backup is another declared role",
	}
}

backup_held if {
	g.backup in declared
	g.backup != g.coordinator
}

# METADATA
# title: The coordinator is agreed in the channel and on the Group Information form
# custom:
#   code: ERR_GROUP_AGREED
deny contains denial if {
	some place in required_agreement
	not place in g.agreed_in
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the coordinator is agreed on {place}",
	}
}

# METADATA
# title: Every member's role is recorded
# custom:
#   code: ERR_GROUP_ROLES
deny contains denial if {
	count(declared) != 6
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every member's role is recorded: six declared roles",
	}
}
