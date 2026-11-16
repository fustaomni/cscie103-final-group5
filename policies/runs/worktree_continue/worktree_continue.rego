# METADATA
# title: worktree_continue
# description: A stopped merge is concluded only when one is in progress and no marker remains (D.298).
package runs.worktree_continue

import rego.v1

# METADATA
# title: The continue plan is supplied, never assumed
# custom:
#   code: ERR_CONTINUE_INPUT_MISSING
deny contains denial if {
	not input.worktree_continue
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no worktree_continue input: an absent plan would read as nothing to refuse",
	}
}

# METADATA
# title: A merge is in progress
# custom:
#   code: ERR_CONTINUE_NO_MERGE
deny contains denial if {
	operation := input.worktree_continue.operation
	operation != "merge"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"no merge is in progress (operation: {operation})",
	}
}

# METADATA
# title: Every tracked change is staged before a merge is concluded
# custom:
#   code: ERR_CONTINUE_UNSTAGED
deny contains denial if {
	some path in input.worktree_continue.unstaged
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path} changed after the merge stopped and is not staged",
	}
}

# METADATA
# title: No conflict marker remains
# custom:
#   code: ERR_CONTINUE_MARKERS
deny contains denial if {
	some path in input.worktree_continue.with_markers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path} still holds a conflict marker; resolve it first",
	}
}
