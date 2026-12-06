# policies/runs/worktree_request/worktree_request.rego

# METADATA
# title: Worktree request policy
# description: A worktree is asked for in a lowercase slug, by someone, for a planned step (D.135).
package runs.worktree_request

import rego.v1

request := input.worktree_request

# METADATA
# title: The worktree request must be observed
# custom:
#   code: ERR_WORKTREE_REQUEST_INPUT_MISSING
deny contains denial if {
	not request.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the worktree request was not observed",
	}
}

# METADATA
# title: A worktree slug is lowercase kebab-case
# custom:
#   code: ERR_WORKTREE_REQUEST_SLUG
deny contains denial if {
	request.contract
	not regex.match(`^[a-z0-9]+(-[a-z0-9]+)*$`, request.slug)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.slug}: a worktree slug is lowercase kebab-case",
	}
}

# METADATA
# title: A worktree serves a planned step
# custom:
#   code: ERR_WORKTREE_REQUEST_UNPLANNED
deny contains denial if {
	request.contract
	count(request.purpose) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.branch}: no planned step is built on this branch",
	}
}

# METADATA
# title: A worktree request names who asked
# custom:
#   code: ERR_WORKTREE_REQUEST_PRINCIPAL_MISSING
deny contains denial if {
	request.contract
	trim_space(request.principal) == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.slug}: the request names no principal",
	}
}

# METADATA
# title: A worktree serves a step not yet done
# custom:
#   code: ERR_WORKTREE_REQUEST_DONE
deny contains denial if {
	request.contract
	count(request.purpose) > 0
	every step in request.purpose {
		step in request.done
	}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.branch}: every planned step on this branch is already done",
	}
}
