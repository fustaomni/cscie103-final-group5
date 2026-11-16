# METADATA
# title: Lineage policy
# description: No script runs a git command that rewrites lineage (D.297).
package runs.lineage

import rego.v1

inventory := input.lineage

rewriting_alone := {"--amend", "reset", "cherry-pick", "filter-branch", "filter-repo", "update-ref"}

# METADATA
# title: The lineage calls must be observed
# custom:
#   code: ERR_LINEAGE_INPUT_MISSING
deny contains denial if {
	not inventory.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the lineage calls were not observed",
	}
}

# METADATA
# title: Something must have been scanned
# custom:
#   code: ERR_LINEAGE_NOTHING_SCANNED
deny contains denial if {
	inventory.contract
	inventory.files_scanned == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no script was scanned, so no git call could be judged",
	}
}

# METADATA
# title: No script runs a git command that rewrites lineage
# custom:
#   code: ERR_LINEAGE_REWRITTEN
deny contains denial if {
	some call in inventory.calls
	rewrites(call)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s:%d runs a git command that rewrites lineage: %s", [
			call.path,
			call.line,
			concat(" ", call.tokens),
		]),
	}
}

rewrites(call) if {
	some token in call.tokens
	token in rewriting_alone
}

rewrites(call) if {
	"rebase" in call.tokens
	not "--abort" in call.tokens
}

rewrites(call) if {
	"push" in call.tokens
	some token in call.tokens
	startswith(token, "--force")
}

rewrites(call) if {
	"push" in call.tokens
	some token in call.tokens
	startswith(token, "+")
}
