# policies/runs/ref_lineage/ref_lineage.rego

# METADATA
# title: Ref lineage policy
# description: git moves a branch or tag only forward and deletes one only once kept (D.500).
package runs.ref_lineage

import rego.v1

transaction := input.ref_lineage

# METADATA
# title: The branch and tag updates must be observed
# custom:
#   code: ERR_REF_LINEAGE_INPUT_MISSING
deny contains denial if {
	not transaction.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the branch and tag updates were not observed",
	}
}

# METADATA
# title: A branch or tag moves only forward
# custom:
#   code: ERR_REF_NOT_FAST_FORWARD
deny contains denial if {
	some update in transaction.updates
	update.kind == "rewrite"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{update.ref}: {update.old} -> {update.new} replaces commits; merge instead",
	}
}

# METADATA
# title: A deleted branch or tag leaves its commits held by another ref
# custom:
#   code: ERR_REF_DELETION_UNPRESERVED
deny contains denial if {
	some update in transaction.updates
	update.kind == "lost_delete"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{update.ref}: deleting {update.old} loses commits no other ref holds",
	}
}

# METADATA
# title: Every branch and tag update's lineage is known
# custom:
#   code: ERR_REF_ANCESTRY_UNKNOWN
deny contains denial if {
	some update in transaction.updates
	update.kind == "unknown"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{update.ref}: whether this update keeps lineage could not be told",
	}
}

# METADATA
# title: No rebase is ever started
# custom:
#   code: ERR_REF_REBASE_REFUSED
deny contains denial if {
	transaction.rebase
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no rebase is ever started here: integrate with a merge commit",
	}
}
