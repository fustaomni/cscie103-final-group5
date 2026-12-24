# policies/runs/worktree_sweep/worktree_sweep.rego

# METADATA
# title: Worktree sweep policy
# description: Only a clean worktree whose pull request merged, never the main one, is removed.
# entrypoint: true
package runs.worktree_sweep

# An ACTION policy (F.224): worktree:sweep proposes, and this judges every proposed removal, so
# the main, an unmerged or a dirty worktree is never removed even when a proposal names one.

import rego.v1

# METADATA
# title: The main worktree is never swept
# description: The main checkout holds develop; removing it would strand every linked worktree.
# custom:
#   code: ERR_WORKTREE_SWEEP_MAIN
deny contains denial if {
	some removal in input.worktree_sweep.removals
	removal.main
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is the main worktree, which is never swept", [removal.path]),
	}
}

# METADATA
# title: Only a worktree whose pull request merged is swept
# description: No merged pull request at its tip, or a tip develop lacks, means possibly active.
# custom:
#   code: ERR_WORKTREE_SWEEP_UNMERGED
deny contains denial if {
	some removal in input.worktree_sweep.removals
	not finished(removal)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has no merged pull request develop holds", [removal.path]),
	}
}

# METADATA
# title: A dirty worktree is never swept
# description: Uncommitted work is active by definition, and git worktree remove is never forced.
# custom:
#   code: ERR_WORKTREE_SWEEP_DIRTY
deny contains denial if {
	some removal in input.worktree_sweep.removals
	not removal.clean
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s holds uncommitted changes, so it stays", [removal.path]),
	}
}

# METADATA
# title: The worktree:sweep request is present
# description: Without it every rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_WORKTREE_SWEEP_INPUT_MISSING
deny contains denial if {
	not input.worktree_sweep
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no worktree_sweep request was supplied, so no rule judged the proposal",
	}
}

# A removal is finished when a merged pull request has its tip and origin/develop holds it. Kept
# after every deny rule, so the incremental rule stays in one place (Regal's messy-rule).
finished(removal) if {
	removal.merged_pr
	removal.contained
}
