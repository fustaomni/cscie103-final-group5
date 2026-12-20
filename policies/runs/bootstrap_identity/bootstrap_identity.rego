# policies/runs/bootstrap_identity/bootstrap_identity.rego

# METADATA
# title: bootstrap_identity
# description: A project's CI principal is provisioned from its names, and its client id is the platform's.
package runs.bootstrap_identity

import rego.v1

# F.235: THE CI PRINCIPAL HOLDS ONLY WHAT A NAMED USE NEEDS. workspace-access to log in and
# deploy, databricks-sql-access to compose evidence through the SQL warehouse; never compute.
_entitlements := {"workspace-access", "databricks-sql-access"}

# METADATA
# title: The bootstrap report is supplied, never assumed
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_INPUT_MISSING
deny contains denial if {
	not input.bootstrap_identity
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bootstrap_identity input: an absent report would read as a client id that agrees",
	}
}

# METADATA
# title: The CI principal exists once provisioned
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_PRINCIPAL_MISSING
deny contains denial if {
	input.bootstrap_identity.platform_client_id == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the platform holds no client id for %s after provisioning it", [
			input.bootstrap_identity.ci_principal,
		]),
	}
}

# METADATA
# title: A declared client id is the one the platform holds
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_CLIENT_ID_DISAGREES
deny contains denial if {
	report := input.bootstrap_identity
	report.declared_client_id != null
	report.platform_client_id != null
	report.declared_client_id != report.platform_client_id
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is declared with client id %s, but the platform holds %s", [
			report.ci_principal,
			report.declared_client_id,
			report.platform_client_id,
		]),
	}
}

# METADATA
# title: Every name a suffixed spec provisions carries the suffix
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_SUFFIX_MISSING
deny contains denial if {
	plan := input.bootstrap_identity
	plan.required_suffix != null
	some name in plan.provisioned
	not endswith(name, plan.required_suffix)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s does not end in %s, so it could be a name a hand-built pipeline uses", [
			name,
			plan.required_suffix,
		]),
	}
}

# METADATA
# title: The CI principal is given only the declared entitlements
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_ENTITLEMENT_UNDECLARED
deny contains denial if {
	access := input.bootstrap_identity
	some entitlement in access.entitlements
	not entitlement in _entitlements
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s would be given %s, which no declared use of the CI principal needs", [
			access.ci_principal,
			entitlement,
		]),
	}
}

# METADATA
# title: The CI principal may only use the declared warehouse
# custom:
#   code: ERR_BOOTSTRAP_IDENTITY_WAREHOUSE_PERMISSION
deny contains denial if {
	access := input.bootstrap_identity
	is_string(access.warehouse_permission)
	access.warehouse_permission != "CAN_USE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s would be given %s on the warehouse; composing needs only CAN_USE", [
			access.ci_principal,
			access.warehouse_permission,
		]),
	}
}
