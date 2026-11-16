# METADATA
# title: ci_secret
# description: CI's secret is rotated only for the one service principal the declaration names.
package runs.ci_secret

import rego.v1

# METADATA
# title: The rotation request is supplied, never assumed
# custom:
#   code: ERR_CI_SECRET_INPUT_MISSING
deny contains denial if {
	not input.ci_secret
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no ci_secret input: an absent request would read as any principal rotated",
	}
}

# METADATA
# title: Exactly one service principal holds the declared client id
# custom:
#   code: ERR_CI_SECRET_PRINCIPAL_UNMATCHED
deny contains denial if {
	matched := count(input.ci_secret.matching)
	matched != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%d service principals hold client id %s, not one", [matched, input.ci_secret.client_id]),
	}
}
