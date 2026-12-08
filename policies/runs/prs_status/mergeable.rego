# policies/runs/prs_status/mergeable.rego
# F.183: a pull request whose REST mergeable_state gh could not give is refused, never shown.
package runs.prs_status

import rego.v1

# METADATA
# title: mergeable state unreadable
# description: gh api repos/{owner}/{repo}/pulls/<n> gave no mergeable_state that parses.
# custom:
#   code: ERR_PRS_MERGEABLE_UNREADABLE
deny contains denial if {
	input.prs_status.mergeable_readable == false
	said := "gh api repos/{owner}/{repo}/pulls/<number> gave no readable mergeable_state"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
