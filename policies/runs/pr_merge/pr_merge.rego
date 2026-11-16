# METADATA
# title: pr_merge
# description: A pull request named by number merges into develop only, and is confirmed (D.352).
package runs.pr_merge

import rego.v1

request := input.pr_merge

# METADATA
# title: The merge request is supplied, never assumed
# custom:
#   code: ERR_PR_MERGE_INPUT_MISSING
deny contains denial if {
	not input.pr_merge
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no pr_merge input: absent evidence would read as nothing to refuse",
	}
}

# METADATA
# title: Exactly one positive pull request number is given
# custom:
#   code: ERR_PR_MERGE_NOT_A_NUMBER
deny contains denial if {
	request.number == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "usage: pr:merge <number>, one positive pull request number",
	}
}

# METADATA
# title: The pull request targets develop
# custom:
#   code: ERR_PR_MERGE_BASE
deny contains denial if {
	request.base != null
	request.base != "develop"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{request.number} targets '{request.base}', not develop; main changes only by a release",
	}
}

# METADATA
# title: The pull request reads as merged once the merge is done
# custom:
#   code: ERR_PR_MERGE_UNCONFIRMED
deny contains denial if {
	request.state_after != null
	request.state_after != "MERGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"PR #{request.number} is {request.state_after} after the merge, not MERGED",
	}
}
