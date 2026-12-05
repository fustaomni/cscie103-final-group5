# policies/runs/publish_ledger/publish_ledger.rego
# One ledger row per publication, repaired and probed after a fault (B.46, PUB-005).
package runs.publish_ledger

import rego.v1

# METADATA
# title: The ledger holds at most one authoritative row per publication_id
# custom:
#   code: ERR_PUBLISH_LEDGER_AUTHORITY
deny contains denial if {
	v := input.publish_ledger
	v.authority != "ONE_ROW_PER_PUBLICATION_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the ledger holds at most one authoritative row per publication_id",
	}
}

# METADATA
# title: The publish task writes PUBLISHED and NOT_PROBED right after the commit
# custom:
#   code: ERR_PUBLISH_LEDGER_FIRST_STATE
deny contains denial if {
	v := input.publish_ledger
	v.first_state != "PUBLISHED_NOT_PROBED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the publish task writes PUBLISHED and NOT_PROBED right after the commit",
	}
}

# METADATA
# title: The next run inserts a ledger row a crash left missing
# custom:
#   code: ERR_PUBLISH_LEDGER_MISSING_ROW
deny contains denial if {
	v := input.publish_ledger
	v.missing_row != "INSERTED_AT_NEXT_RUN_START"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the next run inserts a ledger row a crash left missing",
	}
}

# METADATA
# title: A NOT_PROBED batch is probed before any new work
# custom:
#   code: ERR_PUBLISH_LEDGER_UNPROBED
deny contains denial if {
	v := input.publish_ledger
	v.unprobed != "PROBED_BEFORE_NEW_WORK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a NOT_PROBED batch is probed before any new work",
	}
}

# METADATA
# title: A published batch is never published again
# custom:
#   code: ERR_PUBLISH_LEDGER_REPUBLISH
deny contains denial if {
	v := input.publish_ledger
	v.republish != "NEVER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a published batch is never published again",
	}
}

# METADATA
# title: A failed probe leaves the batch PUBLISHED on SECURITY_HOLD
# custom:
#   code: ERR_PUBLISH_LEDGER_PROBE
deny contains denial if {
	v := input.publish_ledger
	v.failed_probe != "SECURITY_HOLD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failed probe leaves the batch PUBLISHED on SECURITY_HOLD",
	}
}

# METADATA
# title: A failed refresh leaves the batch PUBLISHED and REFRESH_INCOMPLETE
# custom:
#   code: ERR_PUBLISH_LEDGER_REFRESH
deny contains denial if {
	v := input.publish_ledger
	v.failed_refresh != "REFRESH_INCOMPLETE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failed refresh leaves the batch PUBLISHED and REFRESH_INCOMPLETE",
	}
}
