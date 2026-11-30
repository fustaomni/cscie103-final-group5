# policies/runs/model_reconstruction/model_reconstruction.rego
# A rebuilt model is numerically equivalent only within both tolerances (F.38, OPS-007).
package runs.model_reconstruction

import rego.v1

# METADATA
# title: The rebuild uses the same commit
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_COMMIT
deny contains denial if {
	r := input.model_reconstruction
	r.same_commit == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the rebuild does not use the same commit",
	}
}

# METADATA
# title: The rebuild uses the same seed
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_SEED
deny contains denial if {
	r := input.model_reconstruction
	r.same_seed == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the rebuild does not use the same seed",
	}
}

# METADATA
# title: The test MAE is held within 0.5%
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_MAE
deny contains denial if {
	r := input.model_reconstruction
	r.mae_relative_tolerance > 0.005
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the MAE tolerance is looser than 0.5%",
	}
}

# METADATA
# title: Every prediction is held within 1e-6
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_PREDICTION
deny contains denial if {
	r := input.model_reconstruction
	r.prediction_tolerance > 0.000001
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the prediction tolerance is looser than 1e-6",
	}
}

# METADATA
# title: A passing rebuild is labelled NUMERICALLY EQUIVALENT
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_EQUIVALENT
deny contains denial if {
	r := input.model_reconstruction
	r.equivalent_label != "NUMERICALLY EQUIVALENT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a passing rebuild is not labelled NUMERICALLY EQUIVALENT",
	}
}

# METADATA
# title: A failing rebuild is labelled NOT EQUIVALENT
# custom:
#   code: ERR_MODEL_RECONSTRUCTION_NOT_EQUIVALENT
deny contains denial if {
	r := input.model_reconstruction
	r.failing_label != "NOT EQUIVALENT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failing rebuild is not labelled NOT EQUIVALENT",
	}
}
