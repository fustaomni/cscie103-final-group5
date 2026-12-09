# policies/runs/worktree_adopt/adopt.rego
# worktree:adopt continues only a branch origin holds, never over local work (D.564).
package runs.worktree_adopt

import rego.v1

# METADATA
# title: Origin holds the branch
# custom:
#   code: ERR_WORKTREE_ADOPT_REFUSED
deny contains denial if {
	not input.worktree_adopt.held
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("origin does not hold %s, so there is nothing to adopt", [input.worktree_adopt.branch]),
	}
}

# METADATA
# title: The local branch has not diverged from origin
# custom:
#   code: ERR_WORKTREE_ADOPT_REFUSED
deny contains denial if {
	input.worktree_adopt.diverged
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s diverged from origin: adopting it would drop its own commits", [input.worktree_adopt.branch]),
	}
}
