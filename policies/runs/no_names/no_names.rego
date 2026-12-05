# policies/runs/no_names/no_names.rego

# METADATA
# title: no names
# description: No tracked file names a team member, and CI never runs without the denylist (A.25).
package runs.no_names

import rego.v1

# METADATA
# title: The names observation is supplied, never assumed
# custom:
#   code: ERR_NO_NAMES_INPUT_MISSING
deny contains denial if {
	not input.no_names
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no names input: an absent observation would read as no member named",
	}
}

# METADATA
# title: CI holds the denylist, or the gate fails closed
# custom:
#   code: ERR_NO_NAMES_DENYLIST_ABSENT
deny contains denial if {
	input.no_names.ci
	not input.no_names.denylist
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the names denylist is absent in CI: set the TEAM_NAMES_DENYLIST secret",
	}
}

# METADATA
# title: No tracked line names a listed member
# custom:
#   code: ERR_NO_NAMES_MEMBER_NAMED
deny contains denial if {
	some finding in input.no_names.findings
	said := $"{finding.path}:{finding.line} names a team member"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
