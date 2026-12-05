# policies/runs/forecast_acceptance/forecast_acceptance.rego
# The immutable first-accepted forecast (E.17, ML-007), decided over forecast-acceptance/v1.
package runs.forecast_acceptance

import rego.v1

a := input.forecast_acceptance

required_key := {"county", "is_business", "product_type", "is_consumption", "datetime"}

# METADATA
# title: A forecast is accepted once per target hour on the full grain
# custom:
#   code: ERR_FORECAST_ACCEPTANCE_KEY
deny contains denial if {
	some column in required_key
	not column in a.key
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a forecast is accepted once per target hour keyed on {column}",
	}
}

# METADATA
# title: An accepted forecast is never updated
# custom:
#   code: ERR_FORECAST_ACCEPTANCE_MATCHED
deny contains denial if {
	a.matched_action != "none"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an accepted forecast is never updated: the MERGE only inserts when not matched",
	}
}

# METADATA
# title: Every accepted forecast is stamped with accepted_at
# custom:
#   code: ERR_FORECAST_ACCEPTANCE_STAMP
deny contains denial if {
	a.stamp != "accepted_at"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every accepted forecast is stamped with accepted_at",
	}
}

# METADATA
# title: A later forecast for an accepted key is logged, not written
# custom:
#   code: ERR_FORECAST_ACCEPTANCE_LOG
deny contains denial if {
	a.rejected_log != "ops_rejected_forecasts"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a later forecast for an accepted key is logged to ops_rejected_forecasts",
	}
}
