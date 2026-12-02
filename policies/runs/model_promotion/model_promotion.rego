# policies/runs/model_promotion/model_promotion.rego
# The promotion contract (E.15, ML-005), decided over model-promotion/v1.
package runs.model_promotion

import rego.v1

m := input.model_promotion

required := {
	"artifact_loads",
	"output_schema_matches",
	"mae_finite",
	"beats_seasonal_naive",
	"beats_champion_margin",
}

# METADATA
# title: A promotion is judged on the validation period
# custom:
#   code: ERR_MODEL_PROMOTION_PERIOD
deny contains denial if {
	m.judged_on != "VALIDATION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a promotion is judged on the validation period, never the test",
	}
}

# METADATA
# title: A Challenger passes every check before it replaces the Champion
# custom:
#   code: ERR_MODEL_PROMOTION_CHECKS
deny contains denial if {
	some check in required
	not check in m.checks
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a Challenger passes {check} before it replaces the Champion",
	}
}

# METADATA
# title: A Challenger beats the Champion by at least 2 percent
# custom:
#   code: ERR_MODEL_PROMOTION_MARGIN
deny contains denial if {
	m.margin_percent < 2
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a Challenger beats the Champion by at least 2 percent",
	}
}

# METADATA
# title: The test period only reports the selected model
# custom:
#   code: ERR_MODEL_PROMOTION_TEST
deny contains denial if {
	m.test_role != "REPORT_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the test period only reports the selected model",
	}
}

# METADATA
# title: The Champion alias moves only through the promotion task
# custom:
#   code: ERR_MODEL_PROMOTION_ALIAS
deny contains denial if {
	m.alias_mover != "PROMOTION_TASK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the Champion alias moves only through the promotion task",
	}
}

# METADATA
# title: Each promotion decision is logged
# custom:
#   code: ERR_MODEL_PROMOTION_LOG
deny contains denial if {
	m.decision_log != "ops_model_promotions"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each promotion decision is logged to ops_model_promotions",
	}
}
