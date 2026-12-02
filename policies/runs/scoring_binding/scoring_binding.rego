# policies/runs/scoring_binding/scoring_binding.rego
# The scoring model-version binding (E.16, ML-006), decided over scoring-binding/v1.
package runs.scoring_binding

import rego.v1

b := input.scoring_binding

required_grain := {"county", "is_business", "product_type", "is_consumption", "datetime"}

required_lineage := {"batch_id", "model_version", "run_id"}

# METADATA
# title: Scoring loads the model through the Champion alias
# custom:
#   code: ERR_SCORING_BINDING_ALIAS
deny contains denial if {
	b.model_alias != "Champion"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "scoring loads the model through the Champion alias",
	}
}

# METADATA
# title: One forecast per target hour on the full grain
# custom:
#   code: ERR_SCORING_BINDING_GRAIN
deny contains denial if {
	some key in required_grain
	not key in b.grain
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"one forecast per target hour is keyed on {key}",
	}
}

# METADATA
# title: Every forecast row carries its batch, model version and run
# custom:
#   code: ERR_SCORING_BINDING_LINEAGE
deny contains denial if {
	some column in required_lineage
	not column in b.lineage
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"every forecast row carries {column}",
	}
}

# METADATA
# title: Forecasts are merged on the grain, never overwritten
# custom:
#   code: ERR_SCORING_BINDING_WRITE
deny contains denial if {
	b.write_mode != "MERGE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "forecasts are merged on the grain, never overwritten",
	}
}

# METADATA
# title: A forecast for an accepted key is logged, not written
# custom:
#   code: ERR_SCORING_BINDING_LOG
deny contains denial if {
	b.rejected_log != "ops_rejected_forecasts"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a forecast for an accepted key is logged to ops_rejected_forecasts",
	}
}
