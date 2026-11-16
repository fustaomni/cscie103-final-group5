# policies/runs/capability_register/capability_register.rego

# METADATA
# title: capability_register
# description: Every task is a registered capability, held to mise.toml and its own code (D.292).
package runs.capability_register

import rego.v1

# METADATA
# title: The register observation is supplied, never assumed
# custom:
#   code: ERR_CAPABILITIES_INPUT_MISSING
deny contains denial if {
	not input.capability_register
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no capability_register input: an absent observation would read as agreement",
	}
}

# METADATA
# title: A listing reads a register that exists
# custom:
#   code: ERR_CAPABILITIES_UNREGISTERED
deny contains denial if {
	observed := input.capability_register
	observed.mode == "list"
	not observed.registered
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/capabilities.toml does not exist: plan it with capabilities:draft",
	}
}

# METADATA
# title: The register agrees with mise.toml and with each task's code
# custom:
#   code: ERR_CAPABILITIES_DISAGREE
deny contains denial if {
	observed := input.capability_register
	observed.mode == "list"
	some finding in observed.findings
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": finding,
	}
}
