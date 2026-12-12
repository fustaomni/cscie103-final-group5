# policies/runs/prs_status/prs_status.rego

# METADATA
# title: prs_status
# description: Open pull requests are reported only from gh answers that were given and parsed.
package runs.prs_status

import rego.v1

# METADATA
# title: The status request is supplied, never assumed
# custom:
#   code: ERR_PRS_STATUS_INPUT_MISSING
deny contains denial if {
	not input.prs_status
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no prs_status input: an absent request would read as no open pull requests",
	}
}

# METADATA
# title: gh pr list answered and the answer parsed
# custom:
#   code: ERR_PRS_STATUS_LISTING_UNREADABLE
deny contains denial if {
	input.prs_status.listing_readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "gh pr list gave no answer that parses as open pull requests",
	}
}

# METADATA
# title: The merge queue answered and the answer parsed
# custom:
#   code: ERR_PRS_STATUS_QUEUE_UNREADABLE
deny contains denial if {
	input.prs_status.queue_readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "gh api graphql gave no answer that parses as the merge queue",
	}
}
