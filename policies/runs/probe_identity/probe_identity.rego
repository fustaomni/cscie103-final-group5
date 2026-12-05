# policies/runs/probe_identity/probe_identity.rego
# The post-publish probe proves each region sees only its own rows (D.20, SEC-005).
package runs.probe_identity

import rego.v1

# METADATA
# title: The probe runs right after the publish commit, before reconcile_run
# custom:
#   code: ERR_PROBE_IDENTITY_TIMING
deny contains denial if {
	v := input.probe_identity
	v.timing != "AFTER_COMMIT_BEFORE_RECONCILE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the probe runs right after the publish commit, before reconcile_run",
	}
}

# METADATA
# title: Each region's probe runs as its own service principal
# custom:
#   code: ERR_PROBE_IDENTITY_PRINCIPAL
deny contains denial if {
	v := input.probe_identity
	v.identity != "ONE_PRINCIPAL_PER_REGION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each region's probe runs as its own service principal",
	}
}

# METADATA
# title: Both probes run the same publication_id, county, COUNT(*) query
# custom:
#   code: ERR_PROBE_IDENTITY_QUERY
deny contains denial if {
	v := input.probe_identity
	v.query != "PUBLICATION_COUNTY_COUNT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "both probes run the same publication_id, county, COUNT(*) query",
	}
}

# METADATA
# title: The Harju probe sees only Harju and the other probe only the rest
# custom:
#   code: ERR_PROBE_IDENTITY_ISOLATION
deny contains denial if {
	v := input.probe_identity
	v.isolation != "OWN_REGION_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the Harju probe sees only Harju and the other probe only the rest",
	}
}

# METADATA
# title: Each probe's counts equal the staged counts for its group
# custom:
#   code: ERR_PROBE_IDENTITY_COUNTS
deny contains denial if {
	v := input.probe_identity
	v.counts != "EQUAL_STAGED_PER_GROUP"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each probe's counts equal the staged counts for its group",
	}
}

# METADATA
# title: A failed probe revokes SELECT from both groups and records SECURITY_HOLD
# custom:
#   code: ERR_PROBE_IDENTITY_FAILURE
deny contains denial if {
	v := input.probe_identity
	v.on_failure != "REVOKE_AND_SECURITY_HOLD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failed probe revokes SELECT from both groups and records SECURITY_HOLD",
	}
}

# METADATA
# title: A pending manual check is never reported verified
# custom:
#   code: ERR_PROBE_IDENTITY_MANUAL
deny contains denial if {
	v := input.probe_identity
	v.pending_manual != "NEVER_VERIFIED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a pending manual check is never reported verified",
	}
}
