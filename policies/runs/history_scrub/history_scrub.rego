# policies/runs/history_scrub/history_scrub.rego

# METADATA
# title: History scrub policy
# description: A scrub is pushed only when it removed every refused line and nothing else (D.541).
package runs.history_scrub

import rego.v1

scrub := input.history_scrub

rewritten contains sha if {
	some sha in scrub.rewritten
}

expected contains sha if {
	some sha in scrub.expected
}

# METADATA
# title: The scrub must be observed
# custom:
#   code: ERR_HISTORY_SCRUB_INPUT_MISSING
deny contains denial if {
	not scrub.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the scrub was not observed",
	}
}

# METADATA
# title: No refused line remains
# custom:
#   code: ERR_HISTORY_SCRUB_LINE_REMAINS
deny contains denial if {
	some line in scrub.remaining
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"a refused line remains: {line}",
	}
}

# METADATA
# title: Every ref keeps its tree
# custom:
#   code: ERR_HISTORY_SCRUB_TREE_CHANGED
deny contains denial if {
	some ref in scrub.refs
	ref.tree_before != ref.tree_after
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s changed its tree from %s to %s", [
			ref.name,
			ref.tree_before,
			ref.tree_after,
		]),
	}
}

# METADATA
# title: Only the expected commits are rewritten
# custom:
#   code: ERR_HISTORY_SCRUB_UNEXPECTED
deny contains denial if {
	scrub.contract
	rewritten != expected
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("rewrote %d commit(s) where %d were expected", [
			count(rewritten),
			count(expected),
		]),
	}
}

# METADATA
# title: No commit signed before the rewrite is unsigned after it
# custom:
#   code: ERR_HISTORY_SCRUB_SIGNATURE_UNRESTORED
deny contains denial if {
	some sha in scrub.lost_signatures
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{sha} was signed before the rewrite and is not after it",
	}
}

# METADATA
# title: Origin holds no ref the mirror lacks
# custom:
#   code: ERR_HISTORY_SCRUB_UNCOVERED
deny contains denial if {
	some ref in scrub.uncovered
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"origin holds {ref}, which the scrubbed mirror lacks; nothing is pushed",
	}
}
