# METADATA
# title: merge_abort
# description: Only a held merge is abandoned; nothing held, or a rebase, is refused (D.361).
package runs.merge_abort

import rego.v1

# METADATA
# title: The abort plan is supplied, never assumed
# custom:
#   code: ERR_MERGE_ABORT_INPUT_MISSING
deny contains denial if {
	not input.merge_abort
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no merge_abort input: an absent plan would read as nothing to refuse",
	}
}

# METADATA
# title: A merge is held
# custom:
#   code: ERR_MERGE_ABORT_NO_MERGE
deny contains denial if {
	input.merge_abort.operation == "none"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no merge is held: there is nothing to abandon",
	}
}

# METADATA
# title: No rebase is ever managed
# custom:
#   code: ERR_MERGE_ABORT_REBASE
deny contains denial if {
	input.merge_abort.operation == "rebase"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a rebase is in progress: rebases are abandoned in every repository, never managed",
	}
}
