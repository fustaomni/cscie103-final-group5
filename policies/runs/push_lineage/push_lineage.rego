# METADATA
# title: Push lineage policy
# description: A push updates a ref only by a fast-forward of what the remote holds (D.301).
package runs.push_lineage

import rego.v1

pushed := input.push_lineage

# METADATA
# title: The ref updates must be observed
# custom:
#   code: ERR_PUSH_INPUT_MISSING
deny contains denial if {
	not pushed.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the ref updates were not observed",
	}
}

# METADATA
# title: Every ref update is a fast-forward
# custom:
#   code: ERR_PUSH_NOT_FAST_FORWARD
deny contains denial if {
	some update in pushed.updates
	update.ancestry == "not_contained"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s -> %s is not a fast-forward of %s; merge it first, never force", [
			update.local_ref,
			update.remote_ref,
			update.remote_sha,
		]),
	}
}

# METADATA
# title: Every ref update's ancestry is known
# custom:
#   code: ERR_PUSH_ANCESTRY_UNKNOWN
deny contains denial if {
	some update in pushed.updates
	update.ancestry == "unknown"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s -> %s: whether %s is contained could not be told; fetch and merge first", [
			update.local_ref,
			update.remote_ref,
			update.remote_sha,
		]),
	}
}
