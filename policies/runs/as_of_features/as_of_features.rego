# policies/runs/as_of_features/as_of_features.rego
# Features as of the cutoff, from bronze, never from latest-wins silver (E.12).
package runs.as_of_features

import rego.v1

# METADATA
# title: Historical features are rebuilt from append-only bronze
# custom:
#   code: ERR_AS_OF_FEATURES_SOURCE
deny contains denial if {
	m := input.as_of_features
	m.source_layer != "APPEND_ONLY_BRONZE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "historical features are rebuilt from append-only bronze",
	}
}

# METADATA
# title: Only rows at or before the feature cutoff block are eligible
# custom:
#   code: ERR_AS_OF_FEATURES_ELIGIBLE
deny contains denial if {
	m := input.as_of_features
	m.eligible_rows != "DATA_BLOCK_ID_LE_FEATURE_CUTOFF_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "only rows at or before the feature cutoff block are eligible",
	}
}

# METADATA
# title: The winner per key is the highest eligible block
# custom:
#   code: ERR_AS_OF_FEATURES_WINNER
deny contains denial if {
	m := input.as_of_features
	m.winner != "HIGHEST_ELIGIBLE_BLOCK_PER_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the winner per key is the highest eligible block",
	}
}

# METADATA
# title: Each batch's feature snapshot is written once, keyed by manifest_id
# custom:
#   code: ERR_AS_OF_FEATURES_SNAPSHOT
deny contains denial if {
	m := input.as_of_features
	m.snapshot != "WRITTEN_ONCE_PER_BATCH_KEYED_BY_MANIFEST_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each batch's feature snapshot is written once, keyed by manifest_id",
	}
}

# METADATA
# title: Silver feeds only gold reporting, never features
# custom:
#   code: ERR_AS_OF_FEATURES_SILVER
deny contains denial if {
	m := input.as_of_features
	m.silver_use != "GOLD_REPORTING_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver feeds only gold reporting, never features",
	}
}

# METADATA
# title: data_block_id is verified per source, never assumed equal
# custom:
#   code: ERR_AS_OF_FEATURES_BLOCK
deny contains denial if {
	m := input.as_of_features
	m.block_check != "PER_SOURCE_NEVER_ASSUMED_EQUAL"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "data_block_id is verified per source, never assumed equal",
	}
}
