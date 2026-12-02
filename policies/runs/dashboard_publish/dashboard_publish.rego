# policies/runs/dashboard_publish/dashboard_publish.rego
# The dashboard publishes with individual data permissions and a bounded cache (D.27, BI-003).
package runs.dashboard_publish

import rego.v1

# METADATA
# title: The dashboard publishes with individual data permissions
# custom:
#   code: ERR_DASHBOARD_PUBLISH_PERMISSIONS
deny contains denial if {
	r := input.dashboard_publish
	r.data_permissions != "individual"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the dashboard publishes with {r.data_permissions} data permissions, not individual",
	}
}

# METADATA
# title: A viewer's cache is at most 24 hours old
# custom:
#   code: ERR_DASHBOARD_PUBLISH_CACHE
deny contains denial if {
	r := input.dashboard_publish
	r.cache_hours > 24
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a viewer's cache may be {r.cache_hours} hours old, not at most 24",
	}
}

# METADATA
# title: The refresh runs as the job identity
# custom:
#   code: ERR_DASHBOARD_PUBLISH_REFRESH
deny contains denial if {
	r := input.dashboard_publish
	r.refresh_identity != "job"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the refresh runs as {r.refresh_identity}, not as the job identity",
	}
}

# METADATA
# title: The freshness tile shows query_executed_at
# custom:
#   code: ERR_DASHBOARD_PUBLISH_TILE
deny contains denial if {
	r := input.dashboard_publish
	not "query_executed_at" in r.tile_fields
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the freshness tile does not show query_executed_at",
	}
}

# METADATA
# title: Freshness and security are checked under both test users
# custom:
#   code: ERR_DASHBOARD_PUBLISH_USERS
deny contains denial if {
	r := input.dashboard_publish
	checked := count(r.checked_users)
	checked < 2
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"freshness and security are checked under {checked} user, not both",
	}
}
