# policies/runs/bronze_contract/bronze_contract.rego
# Bronze is append-only and refuses rescued data (B.23, ING-005).
package runs.bronze_contract

import rego.v1

# METADATA
# title: A batch with rescued data is refused, never appended
# custom:
#   code: ERR_BRONZE_CONTRACT_RESCUED
deny contains denial if {
	r := input.bronze_contract
	not r.rescued_must_be_null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch with rescued data is appended instead of refused",
	}
}

# METADATA
# title: Bronze is append-only
# custom:
#   code: ERR_BRONZE_CONTRACT_MUTABLE
deny contains denial if {
	r := input.bronze_contract
	not r.append_only
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "bronze accepts UPDATE and DELETE: delta.appendOnly is not true",
	}
}

# METADATA
# title: Bronze reads in PERMISSIVE mode
# custom:
#   code: ERR_BRONZE_CONTRACT_MODE
deny contains denial if {
	r := input.bronze_contract
	r.mode != "PERMISSIVE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"bronze reads in {r.mode} mode, not PERMISSIVE",
	}
}

# METADATA
# title: Bronze rescues into _rescued_data
# custom:
#   code: ERR_BRONZE_CONTRACT_RESCUE
deny contains denial if {
	r := input.bronze_contract
	r.rescued_data_column != "_rescued_data"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"bronze rescues into {r.rescued_data_column}, not _rescued_data",
	}
}

# METADATA
# title: Auto Loader fails on new columns
# custom:
#   code: ERR_BRONZE_CONTRACT_EVOLUTION
deny contains denial if {
	r := input.bronze_contract
	r.schema_evolution != "failOnNewColumns"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"Auto Loader evolves the schema with {r.schema_evolution}, not failOnNewColumns",
	}
}

# METADATA
# title: Auto Loader reads the monitored Volume
# custom:
#   code: ERR_BRONZE_CONTRACT_SOURCE
deny contains denial if {
	r := input.bronze_contract
	r.source != "monitored"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"Auto Loader reads {r.source}, not the monitored Volume",
	}
}
