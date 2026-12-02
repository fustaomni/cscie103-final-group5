# policies/runs/admission_validation/admission_validation.rego
# A file is validated before it is admitted (B.18, ING-002).
package runs.admission_validation

import rego.v1

required_checks := ["HEADER", "COLUMN_COUNT", "VALUE_CAST"]

missing_checks contains check if {
	v := input.admission_validation
	some check in required_checks
	not check in v.checks
}

# METADATA
# title: admit_files reads the whole file once
# custom:
#   code: ERR_ADMISSION_VALIDATION_READS
deny contains denial if {
	v := input.admission_validation
	v.read_passes != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admit_files reads the whole file once",
	}
}

# METADATA
# title: The file is read sequentially in byte order
# custom:
#   code: ERR_ADMISSION_VALIDATION_ORDER
deny contains denial if {
	v := input.admission_validation
	v.read_order != "SEQUENTIAL_BYTE_ORDER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the file is read sequentially in byte order",
	}
}

# METADATA
# title: Validation checks the header, the column count and every value cast
# custom:
#   code: ERR_ADMISSION_VALIDATION_CHECKS
deny contains denial if {
	count(missing_checks) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "validation checks the header, the column count and every value cast to its contract type",
	}
}

# METADATA
# title: Each physical record is numbered 1..n
# custom:
#   code: ERR_ADMISSION_VALIDATION_NUMBERING
deny contains denial if {
	v := input.admission_validation
	v.record_numbering != "PHYSICAL_1_TO_N"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each physical record is numbered 1..n",
	}
}

# METADATA
# title: Any failure rejects the file with per-column counts
# custom:
#   code: ERR_ADMISSION_VALIDATION_FAILURE
deny contains denial if {
	v := input.admission_validation
	v.on_failure != "REJECTED_WITH_COLUMN_COUNTS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "any failure rejects the file with per-column counts",
	}
}

# METADATA
# title: A business-rule break stays validated and is quarantined at the silver write
# custom:
#   code: ERR_ADMISSION_VALIDATION_BUSINESS
deny contains denial if {
	v := input.admission_validation
	v.business_rule_breaks != "VALIDATED_QUARANTINED_AT_SILVER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a business-rule break stays validated and is quarantined at the silver write",
	}
}

# METADATA
# title: Validation runs inside the task's 60 min timeout
# custom:
#   code: ERR_ADMISSION_VALIDATION_TIMEOUT
deny contains denial if {
	v := input.admission_validation
	v.timeout_minutes > 60
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "validation runs inside the task's 60 min timeout",
	}
}

# METADATA
# title: The validation duration is logged per file
# custom:
#   code: ERR_ADMISSION_VALIDATION_DURATION
deny contains denial if {
	v := input.admission_validation
	not v.duration_logged
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the validation duration is logged per file",
	}
}
