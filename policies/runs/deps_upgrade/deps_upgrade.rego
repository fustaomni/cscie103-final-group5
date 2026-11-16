# METADATA
# title: deps_upgrade
# description: Named locked packages rise, and nothing else in uv.lock changes or leaves.
package runs.deps_upgrade

import rego.v1

# METADATA
# title: The upgrade's evidence is supplied, never assumed
# custom:
#   code: ERR_DEPS_UPGRADE_INPUT_MISSING
deny contains denial if {
	not input.deps_upgrade
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deps_upgrade input: an absent upgrade would read as nothing to refuse",
	}
}

# METADATA
# title: At least one locked package is named
# custom:
#   code: ERR_DEPS_UPGRADE_NOTHING_NAMED
deny contains denial if {
	count(input.deps_upgrade.named) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "name at least one locked package: mise run run deps:upgrade <package>",
	}
}

# METADATA
# title: The lock matches pyproject.toml
# custom:
#   code: ERR_DEPS_UPGRADE_LOCK_STALE
deny contains denial if {
	input.deps_upgrade.lock_current == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "uv.lock does not match pyproject.toml after the upgrade",
	}
}

# METADATA
# title: Every named package is locked
# custom:
#   code: ERR_DEPS_UPGRADE_UNLOCKED
deny contains denial if {
	some upgrade in input.deps_upgrade.named
	upgrade.before == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{upgrade.name} is not in uv.lock, so there is nothing to upgrade",
	}
}

# METADATA
# title: Every named package rises to a later release
# custom:
#   code: ERR_DEPS_UPGRADE_NOT_RAISED
deny contains denial if {
	some upgrade in input.deps_upgrade.named
	upgrade.before != null
	not upgrade.rose
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{upgrade.name} went from {upgrade.before} to {upgrade.after}, not a later release",
	}
}

# METADATA
# title: Nothing unnamed changes or leaves the lock
# custom:
#   code: ERR_DEPS_UPGRADE_COLLATERAL
deny contains denial if {
	some name in array.concat(input.deps_upgrade.changed, input.deps_upgrade.removed)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} changed or left uv.lock though it was not named",
	}
}
