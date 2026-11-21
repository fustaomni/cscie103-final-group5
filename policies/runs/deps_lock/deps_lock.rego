# policies/runs/deps_lock/deps_lock.rego

# METADATA
# title: deps_lock
# description: A re-lock moves no locked version, adds or removes nothing, and leaves it current.
package runs.deps_lock

import rego.v1

# METADATA
# title: The re-lock's evidence is supplied, never assumed
# custom:
#   code: ERR_DEPS_LOCK_INPUT_MISSING
deny contains denial if {
	not input.deps_lock
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deps_lock input: an absent re-lock would read as nothing to refuse",
	}
}

# METADATA
# title: The lock matches pyproject.toml
# custom:
#   code: ERR_DEPS_LOCK_STALE
deny contains denial if {
	input.deps_lock.lock_current == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "uv.lock does not match pyproject.toml after the re-lock",
	}
}

# METADATA
# title: Every locked package keeps its version
# custom:
#   code: ERR_DEPS_LOCK_VERSION_CHANGED
deny contains denial if {
	some name in input.deps_lock.changed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} changed version; a re-lock moves none, deps:upgrade does",
	}
}

# METADATA
# title: No package joins or leaves the lock
# custom:
#   code: ERR_DEPS_LOCK_MEMBERSHIP_CHANGED
deny contains denial if {
	some name in array.concat(input.deps_lock.added, input.deps_lock.removed)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} joined or left uv.lock; deps:add adds and deps:remove removes",
	}
}
