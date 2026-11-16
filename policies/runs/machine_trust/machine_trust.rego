# policies/runs/machine_trust/machine_trust.rego

# METADATA
# title: machine_trust
# description: A checkout's mise.toml is trusted only once its gate allows it, by its own path (D.293).
package runs.machine_trust

import rego.v1

# METADATA
# title: The trust decision is supplied, never assumed
# custom:
#   code: ERR_MACHINE_TRUST_INPUT_MISSING
deny contains denial if {
	not input.machine_trust
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no machine_trust input: an absent decision would read as a trusted config",
	}
}

# METADATA
# title: Only a config its gate allows is trusted
# custom:
#   code: ERR_MACHINE_TRUST_UNGATED
deny contains denial if {
	decision := input.machine_trust
	not decision.committed
	not decision.reviewed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{decision.config} is neither committed unmodified nor trusted at a reviewed digest",
	}
}

# METADATA
# title: An allowed config is trusted by mise
# custom:
#   code: ERR_MACHINE_TRUST_FAILED
deny contains denial if {
	decision := input.machine_trust
	decision.committed
	not decision.trusted
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"mise did not trust {decision.config}, so it will load no task from it",
	}
}
