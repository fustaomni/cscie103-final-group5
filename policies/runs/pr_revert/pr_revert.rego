# policies/runs/pr_revert/pr_revert.rego

# METADATA
# title: pr_revert
# description: A merged pull request is undone by one cancelling commit, or refused with the reason.
package runs.pr_revert

import rego.v1

# METADATA
# title: The revert observation is supplied, never assumed
# custom:
#   code: ERR_PR_REVERT_INPUT_MISSING
deny contains denial if {
	not input.pr_revert
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no pr_revert input: an absent observation would read as a revertible merge",
	}
}

# METADATA
# title: A pull request that could not be read is never reverted
# custom:
#   code: ERR_PR_REVERT_UNREAD
deny contains denial if {
	input.pr_revert.read == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{input.pr_revert.number} could not be read: {input.pr_revert.detail}",
	}
}

# METADATA
# title: A pull request that was never merged has nothing to undo
# custom:
#   code: ERR_PR_REVERT_NOT_MERGED
deny contains denial if {
	input.pr_revert.read == true
	input.pr_revert.state != "MERGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{input.pr_revert.number} is {input.pr_revert.state}: nothing was merged",
	}
}

# METADATA
# title: Only work merged into develop is undone here
# custom:
#   code: ERR_PR_REVERT_WRONG_BASE
deny contains denial if {
	input.pr_revert.state == "MERGED"
	input.pr_revert.base != "develop"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{input.pr_revert.number} targeted {input.pr_revert.base}, not develop",
	}
}

# METADATA
# title: A squashed or rebased pull request has no merge commit to invert
# custom:
#   code: ERR_PR_REVERT_NO_MERGE_COMMIT
deny contains denial if {
	input.pr_revert.state == "MERGED"
	input.pr_revert.merge_commit == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{input.pr_revert.number} has no merge commit: revert its commits or fix forward",
	}
}

# METADATA
# title: A revert names the plan steps it undoes
# custom:
#   code: ERR_PR_REVERT_UNTRACED
deny contains denial if {
	input.pr_revert.merge_commit != ""
	count(input.pr_revert.steps) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{input.pr_revert.number}'s commits name no Plan-Step to trace a revert to",
	}
}

# METADATA
# title: Uncommitted work is never swept into a revert
# custom:
#   code: ERR_PR_REVERT_DIRTY
deny contains denial if {
	input.pr_revert.dirty == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pr_revert.branch} has uncommitted changes to tracked files: commit them first",
	}
}

# METADATA
# title: A revert reaches develop by pull request, from a feature branch
# custom:
#   code: ERR_PR_REVERT_PROTECTED
deny contains denial if {
	input.pr_revert.protected == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "revert in a feature worktree: mise run run worktree:add revert-pr-<number>",
	}
}
