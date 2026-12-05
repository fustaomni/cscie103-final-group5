# policies/runs/schema_migration/schema_migration.rego
# A schema change is a backward-compatible migration that survives a crash mid-way (B.32, SLV-007).
package runs.schema_migration

import rego.v1

required_reruns := ["model_signature", "dashboard_saved_queries"]

# METADATA
# title: A schema change only adds a column
# custom:
#   code: ERR_SCHEMA_MIGRATION_CHANGE
deny contains denial if {
	m := input.schema_migration
	m.change != "ADD_COLUMN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a schema change must only add a column",
	}
}

# METADATA
# title: An added column is nullable
# custom:
#   code: ERR_SCHEMA_MIGRATION_NULLABLE
deny contains denial if {
	m := input.schema_migration
	m.nullability != "NULLABLE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an added column must be nullable",
	}
}

# METADATA
# title: The crash proof kills after ALTER TABLE, before the new reader deploys
# custom:
#   code: ERR_SCHEMA_MIGRATION_CRASH
deny contains denial if {
	m := input.schema_migration
	m.crash_point != "AFTER_ALTER_BEFORE_READER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the crash proof must kill after ALTER TABLE, before the new reader deploys",
	}
}

# METADATA
# title: The old reader writes only its declared columns
# custom:
#   code: ERR_SCHEMA_MIGRATION_READER
deny contains denial if {
	m := input.schema_migration
	m.old_reader != "DECLARED_COLUMNS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the old reader must write only its declared columns",
	}
}

# METADATA
# title: The new reader deploys on the same checkpoint
# custom:
#   code: ERR_SCHEMA_MIGRATION_CHECKPOINT
deny contains denial if {
	m := input.schema_migration
	m.checkpoint != "SAME"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the new reader must deploy on the same checkpoint",
	}
}

# METADATA
# title: Business state after the crash equals a clean run
# custom:
#   code: ERR_SCHEMA_MIGRATION_STATE
deny contains denial if {
	m := input.schema_migration
	m.business_state != "EQUALS_CLEAN_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "business state after the crash must equal a clean run",
	}
}

# METADATA
# title: The model signature check and every dashboard saved query rerun
# custom:
#   code: ERR_SCHEMA_MIGRATION_RERUNS
deny contains denial if {
	m := input.schema_migration
	m.reruns != required_reruns
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the model signature check and every dashboard saved query must rerun",
	}
}
