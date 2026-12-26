# policies/source/clean/clean.rego

# METADATA
# title: Source clean policy
# description: Only untracked files inside the worktree are removed, and only when some are named.
# entrypoint: true
package source.clean

# git clean -f -- <paths> removes the untracked files a pathspec names and never a tracked one;
# a path git tracks belongs to source:restore, so it is refused here rather than silently kept.

import rego.v1

# METADATA
# title: At least one path is named
# description: A clean that names nothing has nothing to act on.
# custom:
#   code: ERR_CLEAN_NO_PATHS
deny contains denial if {
	input.clean_plan.paths == []
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "name at least one untracked file to remove",
	}
}

# METADATA
# title: A tracked path is never cleaned
# description: Tracked changes are discarded by source:restore, never removed by clean.
# custom:
#   code: ERR_CLEAN_TRACKED
deny contains denial if {
	some state in input.clean_plan.paths
	state.tracked
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is tracked; source:restore owns tracked paths", [state.path]),
	}
}

# METADATA
# title: Only an untracked file present here is removed
# description: A path git neither tracks nor lists as untracked has nothing to remove.
# custom:
#   code: ERR_CLEAN_NOT_UNTRACKED
deny contains denial if {
	some state in input.clean_plan.paths
	state.inside
	not state.tracked
	not state.untracked
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not an untracked file here, so nothing is removed", [state.path]),
	}
}

# METADATA
# title: Only a path inside the worktree is removed
# description: An absolute path or one that climbs out of the worktree is refused.
# custom:
#   code: ERR_CLEAN_OUTSIDE
deny contains denial if {
	some state in input.clean_plan.paths
	not state.inside
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is outside the worktree", [state.path]),
	}
}
