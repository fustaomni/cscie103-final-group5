# policies/runs/worktree_claim/worktree_claim.rego

# METADATA
# title: Worktree claim policy
# description: A refused claim says why, from both of git's streams (D.543).
package runs.worktree_claim

import rego.v1

refusal := input.worktree_claim

default unexplained := false

unexplained if {
	trim_space(refusal.stdout) == ""
	trim_space(refusal.stderr) == ""
}

default named := "none reported"

named := concat(", ", refusal.failed_jobs) if count(refusal.failed_jobs) > 0

# METADATA
# title: The claim refusal must be observed
# custom:
#   code: ERR_WORKTREE_CLAIM_INPUT_MISSING
deny contains denial if {
	not refusal.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the claim refusal was not observed",
	}
}

# METADATA
# title: A refused claim must say why
# custom:
#   code: ERR_WORKTREE_CLAIM_UNEXPLAINED
deny contains denial if {
	refusal.contract
	unexplained
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s: git push exited %d and said nothing on either stream", [
			refusal.branch,
			refusal.exit_code,
		]),
	}
}

# METADATA
# title: A refused claim names every failed hook job
# custom:
#   code: ERR_WORKTREE_CLAIM_REFUSED
deny contains denial if {
	refusal.contract
	not unexplained
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s: git push exited %d; hook jobs failed: %s", [
			refusal.branch,
			refusal.exit_code,
			named,
		]),
	}
}
