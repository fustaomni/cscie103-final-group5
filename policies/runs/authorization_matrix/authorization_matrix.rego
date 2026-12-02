# policies/runs/authorization_matrix/authorization_matrix.rego
# Access is granted only by declaration (D.14, SEC-001).
package runs.authorization_matrix

import rego.v1

declared(principal) if {
	some role in input.authorization_matrix.roles
	role.principal == principal
}

permitted(grant) if {
	some role in input.authorization_matrix.roles
	role.principal == grant.principal
	some permit in role.permits
	permit.object == grant.object
	grant.action in permit.actions
}

# METADATA
# title: A grant is made only to a principal a role declares
# custom:
#   code: ERR_GRANT_UNDECLARED
deny contains denial if {
	some grant in input.authorization_matrix.grants
	not declared(grant.principal)
	said := sprintf(
		"%s is granted %s on %s, but no role declares that principal",
		[grant.principal, grant.action, grant.object],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A role is granted only the actions its row permits
# custom:
#   code: ERR_ROLE_OUTSIDE_ROW
deny contains denial if {
	some grant in input.authorization_matrix.grants
	declared(grant.principal)
	not permitted(grant)
	said := sprintf(
		"%s is granted %s on %s, outside its role's row",
		[grant.principal, grant.action, grant.object],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
