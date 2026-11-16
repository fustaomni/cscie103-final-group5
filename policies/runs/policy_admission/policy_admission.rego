# policies/runs/policy_admission/policy_admission.rego

# METADATA
# title: policy_admission
# description: A policy set is admitted only by its manifest, its digests and its tests (D.292).
package runs.policy_admission

import rego.v1

# METADATA
# title: The admission observation is supplied, never assumed
# custom:
#   code: ERR_POLICIES_INPUT_MISSING
deny contains denial if {
	not input.policy_admission
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no policy_admission input: an absent observation would read as admission",
	}
}

# METADATA
# title: The repository's policies are admitted by a manifest that exists
# custom:
#   code: ERR_POLICIES_UNMANIFESTED
deny contains denial if {
	observed := input.policy_admission
	observed.mode == "admit"
	not observed.registered
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/policies.toml does not exist: plan each domain with policies:admit --plan",
	}
}

# METADATA
# title: Every declared domain is admitted
# custom:
#   code: ERR_POLICIES_NOT_ADMITTED
deny contains denial if {
	some finding in input.policy_admission.findings
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": finding,
	}
}
