# policies/runs/roles/roles.rego

# METADATA
# title: roles
# description: Every owner and backup a contract or plan title names is a declared role.
package runs.roles

import rego.v1

# METADATA
# title: The roles observation is supplied, never assumed
# custom:
#   code: ERR_ROLES_INPUT_MISSING
deny contains denial if {
	not input.roles
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no roles input: an absent observation would read as every owner declared",
	}
}

# METADATA
# title: A contract's owner and backup are declared roles
# custom:
#   code: ERR_ROLE_OWNER_UNDECLARED
deny contains denial if {
	some claim in input.roles.contract_claims
	not claim.role in input.roles.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s names %s '%s', which is not a declared role", [claim.where, claim.field, claim.role]),
	}
}

# METADATA
# title: A plan title's owner and backup clauses name declared roles
# custom:
#   code: ERR_ROLE_CLAUSE_UNDECLARED
deny contains denial if {
	some claim in input.roles.title_claims
	not claim.role in input.roles.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s names %s '%s', which is not a declared role", [claim.where, claim.field, claim.role]),
	}
}
