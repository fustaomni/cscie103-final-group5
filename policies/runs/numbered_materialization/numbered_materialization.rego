# policies/runs/numbered_materialization/numbered_materialization.rego
# A payload is numbered, checked and published once; a retry repairs only what is missing (B.20).
package runs.numbered_materialization

import rego.v1

required_checks := ["row_count", "sha256"]

required_compares := ["staged_checksum", "final_checksum", "bronze_count"]

# METADATA
# title: Each physical record is numbered in source_row_number
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_NUMBERING
deny contains denial if {
	m := input.numbered_materialization
	m.row_number_column != "source_row_number"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each physical record is numbered 1..n in source_row_number",
	}
}

# METADATA
# title: The numbered copy is built in a staging volume no reader monitors
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_STAGING
deny contains denial if {
	m := input.numbered_materialization
	m.built_in != "UNMONITORED_STAGING_VOLUME"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the numbered copy is built in a staging volume no reader monitors",
	}
}

# METADATA
# title: The staged copy is checked by row count and SHA-256
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_CHECKS
deny contains denial if {
	m := input.numbered_materialization
	m.copy_checks != required_checks
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the staged copy is checked by row count and SHA-256 before it is copied",
	}
}

# METADATA
# title: The final copy is named by its content SHA-256
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_PATH
deny contains denial if {
	m := input.numbered_materialization
	m.final_path != "monitored/<source>/<content_sha256>.csv"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the final copy lands at monitored/<source>/<content_sha256>.csv",
	}
}

# METADATA
# title: admit_files and ingest_silver run in one job with at most 1 concurrent run
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_CONCURRENCY
deny contains denial if {
	m := input.numbered_materialization
	m.max_concurrent_runs != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admit_files and ingest_silver run in one job with at most 1 concurrent run",
	}
}

# METADATA
# title: A payload is ingested only when bronze holds exactly its n rows
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_INGESTED
deny contains denial if {
	m := input.numbered_materialization
	m.ingested_when != "BRONZE_HOLDS_EXACTLY_N_ROWS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a payload is ingested only when bronze holds exactly its n rows",
	}
}

# METADATA
# title: A retry compares both checksums and the bronze count
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_RETRY
deny contains denial if {
	m := input.numbered_materialization
	m.retry_compares != required_compares
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a retry compares the staged checksum, the final checksum and the bronze count",
	}
}

# METADATA
# title: A mismatched copy never listed is deleted and rewritten
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_UNLISTED
deny contains denial if {
	m := input.numbered_materialization
	m.unlisted_mismatch != "DELETE_AND_REWRITE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a mismatched final copy never listed is deleted and rewritten",
	}
}

# METADATA
# title: A mismatched copy already listed fails with an alert
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_LISTED
deny contains denial if {
	m := input.numbered_materialization
	m.listed_mismatch != "FAIL_AND_ALERT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a mismatched final copy already listed fails with an alert",
	}
}

# METADATA
# title: A monitored file is never overwritten
# custom:
#   code: ERR_NUMBERED_MATERIALIZATION_OVERWRITE
deny contains denial if {
	m := input.numbered_materialization
	m.allow_overwrites != false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a monitored file is never overwritten",
	}
}
