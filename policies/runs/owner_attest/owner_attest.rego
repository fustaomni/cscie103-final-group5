# policies/runs/owner_attest/owner_attest.rego

# METADATA
# title: owner_attest
# description: The owner's own groups are read on a named workspace before they are recorded.
package runs.owner_attest

import rego.v1

# METADATA
# title: The attestation request is supplied, never assumed
# custom:
#   code: ERR_OWNER_ATTEST_INPUT_MISSING
deny contains denial if {
	not input.owner_attest
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no owner_attest input: an absent request would record nothing as proven",
	}
}

# METADATA
# title: The workspace the reading is taken on is named
# custom:
#   code: ERR_OWNER_ATTEST_HOST_UNSET
deny contains denial if {
	input.owner_attest.host_set == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the CLI names no signed-in workspace host; sign in with auth:login first",
	}
}

# METADATA
# title: The signed-in user's own groups were read
# custom:
#   code: ERR_OWNER_ATTEST_UNREADABLE
deny contains denial if {
	input.owner_attest.host_set == true
	input.owner_attest.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "databricks current-user me gave no readable answer; sign in as the owner first",
	}
}
