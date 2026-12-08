# policies/runs/history_remap/history_remap.rego

# METADATA
# title: History remap policy
# description: Every HISTORY citation moves to exactly one rewrite, or nothing is written (D.637).
package runs.history_remap

import rego.v1

remap := input.history_remap

# METADATA
# title: The commit map must be observed
# custom:
#   code: ERR_HISTORY_REMAP_INPUT_MISSING
deny contains denial if {
	not remap.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the commit map was not observed",
	}
}

# METADATA
# title: Every citation has a rewrite
# custom:
#   code: ERR_HISTORY_REMAP_UNMATCHED
deny contains denial if {
	some cited in remap.unmatched
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{cited}: no rewritten commit shares its tree and author line",
	}
}

# METADATA
# title: A citation has exactly one rewrite
# custom:
#   code: ERR_HISTORY_REMAP_AMBIGUOUS
deny contains denial if {
	some cited in remap.ambiguous
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{cited}: more than one rewritten commit shares its tree and author line",
	}
}
