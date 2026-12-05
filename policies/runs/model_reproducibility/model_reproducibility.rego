# policies/runs/model_reproducibility/model_reproducibility.rego
# Registered MLflow reproducibility (E.14, ML-004), decided over model-reproducibility/v1.
package runs.model_reproducibility

import rego.v1

m := input.model_reproducibility

required := {
	"git_commit",
	"feature_version",
	"source_clone",
	"fingerprint",
	"splits",
	"parameters",
	"runtime",
	"run_id",
	"model_version",
}

# METADATA
# title: Every registered run logs what reproduces it
# custom:
#   code: ERR_MODEL_REPRODUCIBILITY_LOGGED
deny contains denial if {
	some field in required
	not field in m.logged
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a registered run logs its {field}",
	}
}

# METADATA
# title: The model signature is validated before merge
# custom:
#   code: ERR_MODEL_REPRODUCIBILITY_SIGNATURE
deny contains denial if {
	m.signature != "REQUIRED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the model signature is validated before merge",
	}
}

# METADATA
# title: The test artifacts are validated before merge
# custom:
#   code: ERR_MODEL_REPRODUCIBILITY_TEST_ARTIFACTS
deny contains denial if {
	m.test_artifacts != "REQUIRED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the test artifacts are validated before merge",
	}
}

# METADATA
# title: One run is recreated from its source clone and fingerprint
# custom:
#   code: ERR_MODEL_REPRODUCIBILITY_RECREATION
deny contains denial if {
	m.recreation != "ONE_RUN_RECREATED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "one run is recreated from its source clone and fingerprint",
	}
}

# METADATA
# title: A recreated run is labelled EXACT or LINEAGE_ONLY
# custom:
#   code: ERR_MODEL_REPRODUCIBILITY_LABELS
deny contains denial if {
	{label | some label in m.labels} != {"EXACT", "LINEAGE_ONLY"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a recreated run is labelled EXACT or LINEAGE_ONLY",
	}
}
