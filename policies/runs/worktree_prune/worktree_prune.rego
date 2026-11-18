# policies/runs/worktree_prune/worktree_prune.rego

# METADATA
# title: Worktree prune policy
# description: Only a registration git marks prunable, and not locked, is ever pruned.
# entrypoint: true
package runs.worktree_prune

# An ACTION policy (D.506): worktree:prune proposes, and this judges every proposal, so a live or
# locked worktree's registration is never pruned even when a proposal names one.

import rego.v1

# METADATA
# title: Only a registration git marks prunable is pruned
# description: A worktree whose folder still exists is live, and its registration stays.
# custom:
#   code: ERR_WORKTREE_PRUNE_LIVE
deny contains denial if {
	some candidate in input.worktree_prune.candidates
	not candidate.prunable
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is live: git does not mark it prunable", [candidate.path]),
	}
}

# METADATA
# title: A locked registration is never pruned
# description: A lock keeps a worktree on removable or absent storage; git honours it, and so does this.
# custom:
#   code: ERR_WORKTREE_PRUNE_LOCKED
deny contains denial if {
	some candidate in input.worktree_prune.candidates
	candidate.locked
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is locked, so its registration stays", [candidate.path]),
	}
}

# METADATA
# title: The worktree:prune request is present
# description: Without it every rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_WORKTREE_PRUNE_INPUT_MISSING
deny contains denial if {
	not input.worktree_prune
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no worktree_prune request was supplied, so no rule judged the proposal",
	}
}
