# policies/runs/safeguards/safeguards.rego

# METADATA
# title: safeguards
# description: Every listed safeguard is proven by a proof that kills its mutant (D.292).
package runs.safeguards

import rego.v1

# METADATA
# title: The trial report is supplied, never assumed
# custom:
#   code: ERR_SAFEGUARDS_INPUT_MISSING
deny contains denial if {
	not input.safeguards
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no safeguards input: an absent report would read as every guard proven",
	}
}

# METADATA
# title: At least one safeguard is listed
# custom:
#   code: ERR_SAFEGUARDS_EMPTY
deny contains denial if {
	count(input.safeguards.trials) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/safeguards.toml lists no safeguard: a register of none proves nothing",
	}
}

# METADATA
# title: Every listed safeguard is killed by its proof
# custom:
#   code: ERR_SAFEGUARD_UNPROVEN
deny contains denial if {
	some tried in input.safeguards.trials
	tried.outcome != "killed"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{tried.id}: {tried.outcome}: {tried.detail}",
	}
}
