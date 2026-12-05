# policies/runs/viewer_ids/viewer_ids.rego
# Four independent publication and viewer IDs, never merged (D.29, BI-005).
package runs.viewer_ids

import rego.v1

# METADATA
# title: The four batch IDs are kept apart and never merged
# custom:
#   code: ERR_VIEWER_IDS_MERGED
deny contains denial if {
	v := input.viewer_ids
	v.batch_ids != "FOUR_NEVER_MERGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the four batch IDs are kept apart and never merged",
	}
}

# METADATA
# title: While a batch is held nothing is served
# custom:
#   code: ERR_VIEWER_IDS_HELD
deny contains denial if {
	v := input.viewer_ids
	v.held_batch != "NOTHING_SERVED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "while a batch is held nothing is served",
	}
}

# METADATA
# title: Under a security hold nothing is currently queryable
# custom:
#   code: ERR_VIEWER_IDS_QUERYABLE
deny contains denial if {
	v := input.viewer_ids
	v.queryable_under_hold != "NONE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "under a security hold nothing is currently queryable",
	}
}

# METADATA
# title: Viewer currency is judged against the currently queryable batch
# custom:
#   code: ERR_VIEWER_IDS_CURRENCY
deny contains denial if {
	v := input.viewer_ids
	v.viewer_currency != "JUDGED_AGAINST_CURRENTLY_QUERYABLE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "viewer currency is judged against the currently queryable batch",
	}
}

# METADATA
# title: No queryable batch shows UNAVAILABLE, never current or verified
# custom:
#   code: ERR_VIEWER_IDS_UNAVAILABLE
deny contains denial if {
	v := input.viewer_ids
	v.none_status != "UNAVAILABLE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no queryable batch shows UNAVAILABLE, never current or verified",
	}
}

# METADATA
# title: Any security hold fails security acceptance whatever a cache shows
# custom:
#   code: ERR_VIEWER_IDS_HOLD
deny contains denial if {
	v := input.viewer_ids
	v.hold_acceptance != "SECURITY_HOLD_FAILS_ACCEPTANCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "any security hold fails security acceptance whatever a cache shows",
	}
}

# METADATA
# title: Viewer evidence is the schedule run history and the session publication_id
# custom:
#   code: ERR_VIEWER_IDS_EVIDENCE
deny contains denial if {
	v := input.viewer_ids
	v.viewer_evidence != "SCHEDULE_HISTORY_AND_SESSION_PUBLICATION_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "viewer evidence is the schedule run history and the session publication_id",
	}
}

# METADATA
# title: A rollback is a new publication with its own verification
# custom:
#   code: ERR_VIEWER_IDS_ROLLBACK
deny contains denial if {
	v := input.viewer_ids
	v.rollback != "NEW_PUBLICATION_WITH_OWN_VERIFICATION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a rollback is a new publication with its own verification",
	}
}
