# policies/runs/retry_recovery/retry_recovery.rego
# Injected failures repair to a clean run and retries do only what is missing (F.35, OPS-004).
package runs.retry_recovery

import rego.v1

required_compares := {"staged_checksum", "final_checksum", "bronze_count"}

# METADATA
# title: A repaired run ends equal to a clean run
# custom:
#   code: ERR_RETRY_RECOVERY_CLEAN
deny contains denial if {
	r := input.retry_recovery
	not r.ends_equal_clean_run
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a repaired run does not end equal to a clean run",
	}
}

# METADATA
# title: A failure is injected before and after every write
# custom:
#   code: ERR_RETRY_RECOVERY_COVERAGE
deny contains denial if {
	r := input.retry_recovery
	some w in r.writes
	some phase, injected in {"before": r.injected_before, "after": r.injected_after}
	not w in injected
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"no failure is injected {phase} the {w} write",
	}
}

# METADATA
# title: No batch shows COMPLETE before its writes finish
# custom:
#   code: ERR_RETRY_RECOVERY_EARLY
deny contains denial if {
	r := input.retry_recovery
	r.complete_before_writes == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a batch shows COMPLETE before its writes finish",
	}
}

# METADATA
# title: A retry compares checksums and the bronze count
# custom:
#   code: ERR_RETRY_RECOVERY_COMPARES
deny contains denial if {
	r := input.retry_recovery
	some c in required_compares
	not c in r.retry_compares
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a retry does not compare {c}",
	}
}

# METADATA
# title: A retry never trusts the state row alone
# custom:
#   code: ERR_RETRY_RECOVERY_STATE_ROW
deny contains denial if {
	r := input.retry_recovery
	r.retry_trusts_state_row == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a retry trusts the state row alone",
	}
}
