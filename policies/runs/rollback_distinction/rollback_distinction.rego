# policies/runs/rollback_distinction/rollback_distinction.rego
# Code, data and model rollbacks are kept apart (F.40, OPS-009).
package runs.rollback_distinction

import rego.v1

required_rollbacks := ["CODE", "DATA", "MODEL"]

missing_rollbacks contains kind if {
	r := input.rollback_distinction
	some kind in required_rollbacks
	not kind in r.rollbacks
}

# METADATA
# title: Code, data and model rollbacks are kept apart
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_KINDS
deny contains denial if {
	count(missing_rollbacks) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "code, data and model rollbacks are kept apart",
	}
}

# METADATA
# title: A code rollback redeploys the previous release tag
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_CODE
deny contains denial if {
	r := input.rollback_distinction
	r.code_rollback != "PREVIOUS_RELEASE_TAG"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a code rollback redeploys the previous release tag",
	}
}

# METADATA
# title: A data rollback restores silver, then the gold MERGE recomputes gold
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_DATA
deny contains denial if {
	r := input.rollback_distinction
	r.data_rollback != "RESTORE_SILVER_THEN_GOLD_MERGE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a data rollback restores silver, then the gold MERGE recomputes gold",
	}
}

# METADATA
# title: A model rollback moves the Champion alias to the previous version
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_MODEL
deny contains denial if {
	r := input.rollback_distinction
	r.model_rollback != "CHAMPION_TO_PREVIOUS_VERSION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a model rollback moves the Champion alias to the previous version",
	}
}

# METADATA
# title: A model rollback affects future scoring only
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_SCOPE
deny contains denial if {
	r := input.rollback_distinction
	r.model_rollback_scope != "FUTURE_SCORING_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a model rollback affects future scoring only",
	}
}

# METADATA
# title: Silver keeps 30 days of history to restore from
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_RETENTION
deny contains denial if {
	r := input.rollback_distinction
	r.retention_days < 30
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver keeps 30 days of history to restore from",
	}
}

# METADATA
# title: The previous release tag is tested against the current schema
# custom:
#   code: ERR_ROLLBACK_DISTINCTION_COMPAT
deny contains denial if {
	r := input.rollback_distinction
	r.compatibility_test != "PREVIOUS_TAG_ON_CURRENT_SCHEMA"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the previous release tag is tested against the current schema",
	}
}
