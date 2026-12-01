# policies/contracts/registry/registry.rego

# METADATA
# title: contract registry
# description: Every contract is in a declared family and approved by another role at its bytes.
package contracts.registry

import rego.v1

# METADATA
# title: The registry observation is supplied, never assumed
# custom:
#   code: ERR_CONTRACT_REGISTRY_INPUT_MISSING
deny contains denial if {
	not input.registry
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no registry input: an absent observation would read as every contract governed",
	}
}

# METADATA
# title: A contract names a declared family
# custom:
#   code: ERR_CONTRACT_FAMILY_UNDECLARED
deny contains denial if {
	some entry in input.registry.contracts
	not entry.family in input.registry.families
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s names family '%s', which is not declared", [entry.id, entry.family]),
	}
}

# METADATA
# title: An approval holds only at the bytes it approved
# custom:
#   code: ERR_CONTRACT_CHANGED_AFTER_APPROVAL
deny contains denial if {
	some entry in input.registry.contracts
	entry.state == "approved"
	entry.approved_sha256 != entry.actual_sha256
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s changed after its approval, so it is a draft again", [entry.id]),
	}
}

# METADATA
# title: The role that wrote a contract never approves it
# custom:
#   code: ERR_CONTRACT_SELF_APPROVED
deny contains denial if {
	some entry in input.registry.contracts
	entry.approver == entry.author
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is approved by its own author role, %s", [entry.id, entry.author]),
	}
}
