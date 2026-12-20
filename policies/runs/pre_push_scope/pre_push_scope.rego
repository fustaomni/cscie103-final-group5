# policies/runs/pre_push_scope/pre_push_scope.rego

# METADATA
# title: pre_push_scope
# description: A push skips the offline gate only when it does nothing but retire branches (F.222).
package runs.pre_push_scope

import rego.v1

scope := input.pre_push_scope

# METADATA
# title: The push's ref lines were read
# custom:
#   code: ERR_PRE_PUSH_SCOPE_UNREAD
deny contains denial if {
	not scope.read
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the push's ref lines were not read: the offline gate runs",
	}
}

# METADATA
# title: The push names at least one ref update
# custom:
#   code: ERR_PRE_PUSH_SCOPE_EMPTY
deny contains denial if {
	scope.read
	count(scope.updates) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the push named no ref update: the offline gate runs",
	}
}

# METADATA
# title: Every ref update archives or deletes a retired branch
# custom:
#   code: ERR_PRE_PUSH_SCOPE_CODE_PUSH
deny contains denial if {
	some update in scope.updates
	not _retiring(update)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s -> %s is not a retirement: the offline gate runs", [
			update.local_ref,
			update.remote_ref,
		]),
	}
}

_retiring(update) if {
	update.ancestry == "new"
	startswith(update.remote_ref, "refs/tags/archive/")
}

_retiring(update) if {
	update.ancestry == "delete"
	startswith(update.remote_ref, "refs/heads/feature/")
}
