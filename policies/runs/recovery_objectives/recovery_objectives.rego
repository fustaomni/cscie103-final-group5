# policies/runs/recovery_objectives/recovery_objectives.rego
# Recovery meets its RPO and RTO, every step declared and timed (F.39, OPS-008).
package runs.recovery_objectives

import rego.v1

required_steps := {
	"kaggle_download",
	"schemas_grants_row_filters",
	"bronze_to_gold",
	"model_retrain_register",
	"champion_alias",
	"scoring",
	"jobs",
	"dashboard_publish_schedule",
}

# METADATA
# title: At most one daily batch of data is lost
# custom:
#   code: ERR_RECOVERY_OBJECTIVES_RPO
deny contains denial if {
	r := input.recovery_objectives
	r.rpo_hours > 24
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the RPO loses more than one daily batch",
	}
}

# METADATA
# title: Recovery finishes within 4 hours
# custom:
#   code: ERR_RECOVERY_OBJECTIVES_RTO
deny contains denial if {
	r := input.recovery_objectives
	r.rto_hours > 4
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the RTO exceeds 4 hours",
	}
}

# METADATA
# title: A full recovery rebuilds every step
# custom:
#   code: ERR_RECOVERY_OBJECTIVES_STEPS
deny contains denial if {
	r := input.recovery_objectives
	some s in required_steps
	not s in r.steps
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"recovery does not include {s}",
	}
}

# METADATA
# title: Every recovery step is timed separately
# custom:
#   code: ERR_RECOVERY_OBJECTIVES_TIMED
deny contains denial if {
	r := input.recovery_objectives
	r.timed_separately == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "recovery steps are not timed separately",
	}
}

# METADATA
# title: A skipped or reused step is labelled PARTIAL RECOVERY
# custom:
#   code: ERR_RECOVERY_OBJECTIVES_PARTIAL
deny contains denial if {
	r := input.recovery_objectives
	r.partial_label != "PARTIAL RECOVERY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a skipped or reused step is not labelled PARTIAL RECOVERY",
	}
}
