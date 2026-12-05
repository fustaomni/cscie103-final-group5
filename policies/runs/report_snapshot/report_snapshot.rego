# policies/runs/report_snapshot/report_snapshot.rego
# report_published is the current snapshot of one committed batch (B.42, PUB-002).
package runs.report_snapshot

import rego.v1

# METADATA
# title: The report holds only the latest committed batch
# custom:
#   code: ERR_REPORT_SNAPSHOT_HOLDS
deny contains denial if {
	v := input.report_snapshot
	v.holds != "LATEST_COMMITTED_BATCH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the report holds only the latest committed batch",
	}
}

# METADATA
# title: The snapshot is verified before it is committed
# custom:
#   code: ERR_REPORT_SNAPSHOT_VERIFIED
deny contains denial if {
	v := input.report_snapshot
	v.verified != "BEFORE_COMMIT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the snapshot is verified before it is committed",
	}
}

# METADATA
# title: The snapshot's security state is recorded apart from it
# custom:
#   code: ERR_REPORT_SNAPSHOT_SECURITY
deny contains denial if {
	v := input.report_snapshot
	v.security_state != "RECORDED_APART"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the snapshot's security state is recorded apart from it",
	}
}

# METADATA
# title: Each snapshot's publication_id equals its batch_id
# custom:
#   code: ERR_REPORT_SNAPSHOT_PUBLICATION
deny contains denial if {
	v := input.report_snapshot
	v.publication_id != "BATCH_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each snapshot's publication_id equals its batch_id",
	}
}

# METADATA
# title: A snapshot holds exactly one publication_id
# custom:
#   code: ERR_REPORT_SNAPSHOT_COUNT
deny contains denial if {
	v := input.report_snapshot
	v.publications_per_snapshot != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a snapshot holds exactly one publication_id",
	}
}

# METADATA
# title: A NULL origin_model_version marks only a NO_FORECAST row
# custom:
#   code: ERR_REPORT_SNAPSHOT_MODEL_VERSION
deny contains denial if {
	v := input.report_snapshot
	v.null_model_version_only_for != "NO_FORECAST"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a NULL origin_model_version marks only a NO_FORECAST row",
	}
}

# METADATA
# title: The session time zone is UTC
# custom:
#   code: ERR_REPORT_SNAPSHOT_TIME_ZONE
deny contains denial if {
	v := input.report_snapshot
	v.session_time_zone != "UTC"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the session time zone is UTC",
	}
}
