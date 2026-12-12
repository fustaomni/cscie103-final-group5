# policies/runs/clone_retire/clone_retire.rego

# METADATA
# title: Clone retire policy
# description: A checkout is deleted only when none of its work would be lost (D.639).
package runs.clone_retire

import rego.v1

retiring := input.clone_retire

# METADATA
# title: The checkout must be observed
# custom:
#   code: ERR_CLONE_RETIRE_INPUT_MISSING
deny contains denial if {
	not retiring.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the checkout was not observed",
	}
}

# METADATA
# title: The checkout is one git can list
# custom:
#   code: ERR_CLONE_RETIRE_NOT_A_CHECKOUT
deny contains denial if {
	count(retiring.worktrees) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has no worktree git can list", [retiring.checkout]),
	}
}

# METADATA
# title: No worktree holds uncommitted work
# custom:
#   code: ERR_CLONE_RETIRE_UNCOMMITTED
deny contains denial if {
	some worktree in retiring.worktrees
	worktree.dirty
	not worktree.held
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s holds uncommitted work", [worktree.path]),
	}
}

# METADATA
# title: No branch holds work origin lacks
# custom:
#   code: ERR_CLONE_RETIRE_UNPUSHED
deny contains denial if {
	some branch in retiring.unpushed
	not branch in retiring.held
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{branch} holds work origin lacks",
	}
}

# METADATA
# title: The stash is empty
# custom:
#   code: ERR_CLONE_RETIRE_STASHED
deny contains denial if {
	retiring.stashed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s holds stashed work", [retiring.checkout]),
	}
}
