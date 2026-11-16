# policies/runs/credentials/credentials.rego

# METADATA
# title: credentials
# description: Every credential the hub retired is gone, and confirmed gone.
package runs.credentials

import rego.v1

# The credentials judged, under one short name so each rule's comprehension fits a line.
entries := input.credentials.credentials

# METADATA
# title: The credential audit is supplied, never assumed
# custom:
#   code: ERR_CREDENTIALS_INPUT_MISSING
deny contains denial if {
	not input.credentials
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no credentials input: an absent audit would read as every credential gone",
	}
}

# METADATA
# title: A declaration that cannot be read judges nothing
# custom:
#   code: ERR_CREDENTIALS_UNREADABLE
deny contains denial if {
	input.credentials.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the declaration could not be read: {input.credentials.detail}",
	}
}

# METADATA
# title: A retired credential is not live
# custom:
#   code: ERR_CREDENTIALS_LIVE
deny contains denial if {
	live := [sprintf("%s (%s)", [c.identity, c.reason]) | some c in entries; c.state == "live"]
	count(live) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"still live, see mise run run security:credentials --revoke: {concat("; ", live)}",
	}
}

# METADATA
# title: A credential not confirmed gone is not gone
# custom:
#   code: ERR_CREDENTIALS_UNVERIFIABLE
deny contains denial if {
	unseen := [sprintf("%s (%s)", [c.identity, c.reason]) | some c in entries; c.state == "unverifiable"]
	count(unseen) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"not confirmed gone: {concat("; ", unseen)}",
	}
}
