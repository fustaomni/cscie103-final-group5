# policies/runs/clone_lineage/clone_lineage.rego

# METADATA
# title: Clone lineage policy
# description: A checkout is used only when its HEAD descends from the lineage epoch (D.635).
package runs.clone_lineage

import rego.v1

checked := input.clone_lineage

# METADATA
# title: The checkout's lineage must be observed
# custom:
#   code: ERR_CLONE_LINEAGE_INPUT_MISSING
deny contains denial if {
	not checked.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the checkout's lineage was not observed",
	}
}

# METADATA
# title: HEAD descends from the lineage epoch
# custom:
#   code: ERR_CLONE_LINEAGE_NOT_HELD
deny contains denial if {
	checked.head != "held"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s: HEAD does not descend from lineage epoch %s; clone afresh", [
			checked.repo,
			checked.epoch,
		]),
	}
}
