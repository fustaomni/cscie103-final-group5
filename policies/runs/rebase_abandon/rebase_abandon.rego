# policies/runs/rebase_abandon/rebase_abandon.rego

# METADATA
# title: rebase_abandon
# description: Only a rebase stopped before D.298 is abandoned; a merge or nothing is refused (D.475).
package runs.rebase_abandon

import rego.v1

# METADATA
# title: The abandon plan is supplied, never assumed
# custom:
#   code: ERR_REBASE_ABANDON_INPUT_MISSING
deny contains denial if {
	not input.rebase_abandon
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no rebase_abandon input: an absent plan would read as nothing to refuse",
	}
}

# METADATA
# title: A rebase is stopped
# custom:
#   code: ERR_REBASE_ABANDON_NO_REBASE
deny contains denial if {
	input.rebase_abandon.operation == "none"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no rebase is stopped: there is nothing to abandon",
	}
}

# METADATA
# title: A held merge is merge:abort's
# custom:
#   code: ERR_REBASE_ABANDON_MERGE
deny contains denial if {
	input.rebase_abandon.operation == "merge"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a merge is held: merge:abort abandons it, never rebase:abandon",
	}
}

# METADATA
# title: The branch the rebase began from is known
# custom:
#   code: ERR_REBASE_ABANDON_ORIGIN_UNKNOWN
deny contains denial if {
	input.rebase_abandon.operation == "rebase"
	input.rebase_abandon.branch == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "git recorded no branch for this rebase, so nothing can prove it is restored",
	}
}
