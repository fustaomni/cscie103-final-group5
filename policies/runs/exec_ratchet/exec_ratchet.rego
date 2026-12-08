# policies/runs/exec_ratchet/exec_ratchet.rego

# METADATA
# title: Direct subprocess ratchet
# description: No script holds more direct subprocess calls than the committed baseline (D.146).
package runs.exec_ratchet

import rego.v1

inventory := input.exec_inventory

# METADATA
# title: The subprocess inventory must be observed
# custom:
#   code: ERR_EXEC_RATCHET_INPUT_MISSING
deny contains denial if {
	not inventory.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the subprocess inventory was not observed",
	}
}

# METADATA
# title: The ratchet examined at least one script
# custom:
#   code: ERR_EXEC_RATCHET_NOTHING_SCANNED
deny contains denial if {
	inventory.contract
	inventory.scanned == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no script was scanned, so the ratchet judged nothing",
	}
}

# METADATA
# title: No script gains a direct subprocess call
# custom:
#   code: ERR_EXEC_RATCHET_EXCEEDED
deny contains denial if {
	inventory.contract
	some path, calls in inventory.counts
	allowed := object.get(inventory.baseline, path, 0)
	calls > allowed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path}: {calls} direct subprocess call(s), the baseline allows {allowed}",
	}
}
