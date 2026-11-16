# policies/runs/pull/pull.rego

# METADATA
# title: pull
# description: A feature branch is fast-forwarded from its upstream, or refused with the reason.
package runs.pull

import rego.v1

# METADATA
# title: The pull observation is supplied, never assumed
# custom:
#   code: ERR_PULL_INPUT_MISSING
deny contains denial if {
	not input.pull
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no pull input: an absent observation would read as a branch already level",
	}
}

# METADATA
# title: A detached HEAD has no branch to bring up to date
# custom:
#   code: ERR_PULL_DETACHED
deny contains denial if {
	input.pull.branch == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "HEAD is detached: there is no branch to fast-forward",
	}
}

# METADATA
# title: The long-lived branches are sync's
# custom:
#   code: ERR_PULL_PROTECTED
deny contains denial if {
	input.pull.protected == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pull.branch} is long-lived: run mise run run sync, which follows the lock",
	}
}

# METADATA
# title: A fast-forward moves the working tree, so tracked changes stop it
# custom:
#   code: ERR_PULL_DIRTY
deny contains denial if {
	input.pull.tracked_dirty == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pull.branch} has uncommitted changes to tracked files: commit them first",
	}
}

# METADATA
# title: A branch with no upstream has nothing to fast-forward from
# custom:
#   code: ERR_PULL_NO_UPSTREAM
deny contains denial if {
	input.pull.branch != ""
	input.pull.protected == false
	input.pull.upstream == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pull.branch} has no upstream: publish it first with mise run run pr",
	}
}

# METADATA
# title: An upstream that could not be fetched is never read as level
# custom:
#   code: ERR_PULL_UNFETCHED
deny contains denial if {
	input.pull.upstream != ""
	input.pull.fetched == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pull.upstream} could not be fetched: {input.pull.detail}",
	}
}

# METADATA
# title: A branch with commits its upstream lacks is never merged into it
# custom:
#   code: ERR_PULL_DIVERGED
deny contains denial if {
	input.pull.ahead > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.pull.branch} is {input.pull.ahead} ahead, {input.pull.behind} behind: pull never merges",
	}
}
