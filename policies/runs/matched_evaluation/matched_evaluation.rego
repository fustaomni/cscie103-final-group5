# policies/runs/matched_evaluation/matched_evaluation.rego
# Matched-only unbiased evaluation (E.18, ML-008), decided over matched-evaluation/v1.
package runs.matched_evaluation

import rego.v1

e := input.matched_evaluation

required_grain := {"county", "is_business", "product_type", "is_consumption", "datetime"}

# METADATA
# title: A prediction joins its actual on the full grain
# custom:
#   code: ERR_MATCHED_EVALUATION_GRAIN
deny contains denial if {
	some column in required_grain
	not column in e.grain
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a prediction joins its actual on {column}",
	}
}

# METADATA
# title: Each prediction matches at most one actual
# custom:
#   code: ERR_MATCHED_EVALUATION_FANOUT
deny contains denial if {
	e.actuals_per_prediction != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each prediction matches at most one actual",
	}
}

# METADATA
# title: MAE is scored on matched pairs only
# custom:
#   code: ERR_MATCHED_EVALUATION_SCORED
deny contains denial if {
	e.scored_on != "MATCHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "MAE is scored on matched pairs only",
	}
}

# METADATA
# title: A forecast without a revealed actual is counted as PENDING
# custom:
#   code: ERR_MATCHED_EVALUATION_PENDING
deny contains denial if {
	e.unmatched != "PENDING"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a forecast without a revealed actual is PENDING, never scored as zero error",
	}
}
