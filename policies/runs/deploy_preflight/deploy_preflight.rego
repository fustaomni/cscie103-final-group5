# policies/runs/deploy_preflight/deploy_preflight.rego

# METADATA
# title: deploy_preflight
# description: A deploy runs only with its inputs supplied, its plan on its own resources, the owner admin.
package runs.deploy_preflight

import rego.v1

_request := input.deploy_preflight

# What the workspace showed for the owner's address (F.203). Absent fields read as unknown, so
# an older observation's owner_admin false still meets exactly one owner rule below.
_owner_listed := object.get(_request, "owner_listed", null)

_owner_groups := object.get(_request, "owner_groups", null)

# F.205: the owner's own record of their groups, for when this principal is shown none. It counts
# only for this host and owner, naming admins, observed within _attestation_hours, never ahead.
_attestation_hours := 168

_attested if {
	_request.attested_host == true
	_request.attested_owner == true
	_request.attested_admin == true
	_request.attested_age_hours >= 0
	_request.attested_age_hours <= _attestation_hours
}

# METADATA
# title: The preflight request is supplied, never assumed
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_INPUT_MISSING
deny contains denial if {
	not input.deploy_preflight
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deploy_preflight input: an absent observation would read as cleared to deploy",
	}
}

# METADATA
# title: The target is one databricks.yml declares
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_TARGET_UNDECLARED
deny contains denial if {
	_request.target_declared == false
	target := _request.target
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{target} is not a target databricks.yml declares",
	}
}

# METADATA
# title: deploy.yml supplies every variable declared without a default
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_VARIABLE_UNSUPPLIED
deny contains denial if {
	some name in _request.required
	not name in _request.supplied
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"deploy.yml does not supply BUNDLE_VAR_{name}, declared without a default",
	}
}

# METADATA
# title: Every variable declared without a default is set
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_VARIABLE_UNSET
deny contains denial if {
	some name in _request.unset
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} is unset: set BUNDLE_VAR_{name} before deploying",
	}
}

# METADATA
# title: The target deploys its dashboard as a bundle resource
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_DASHBOARD_UNDECLARED
deny contains denial if {
	count(_request.dashboards) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the bundle declares no dashboard resource, so the deploy would publish none",
	}
}

# METADATA
# title: No dashboard id is typed as a variable
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_DASHBOARD_ID_TYPED
deny contains denial if {
	some name in _request.typed_dashboard_ids
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} types a dashboard id: the dashboard is a bundle resource, referenced by key",
	}
}

# METADATA
# title: The plan acts only on resources this bundle declares
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_RESOURCE_FOREIGN
deny contains denial if {
	some key in _request.foreign
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the plan acts on {key}, a resource this bundle did not create",
	}
}

# METADATA
# title: No planned create takes a name a workspace object holds
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_NAME_TAKEN
deny contains denial if {
	some name in _request.taken
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the plan creates {name}, a name a workspace object already holds",
	}
}

# METADATA
# title: The account owner is declared
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_OWNER_UNDECLARED
deny contains denial if {
	_request.owner_declared == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "BUNDLE_VAR_owner_email is unset, so the account owner's admin role cannot be checked",
	}
}

# METADATA
# title: The declared owner's address names a workspace user
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_OWNER_UNLISTED
deny contains denial if {
	_request.owner_admin == false
	_owner_listed == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no workspace user is listed under the owner address: not a userName here, or not listable",
	}
}

# METADATA
# title: The declared owner's groups are shown to the deploying principal
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_OWNER_GROUPS_UNREAD
deny contains denial if {
	_request.owner_admin == false
	_owner_listed != 0
	_owner_groups == []
	not _attested
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no groups shown to this principal, and no fresh owner:attest record names admins",
	}
}

# METADATA
# title: The account owner is still a workspace admin
# custom:
#   code: ERR_DEPLOY_PREFLIGHT_OWNER_NOT_ADMIN
deny contains denial if {
	_request.owner_admin == false
	_owner_groups != []
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the declared account owner is no longer in the workspace admins group: nothing deploys",
	}
}
