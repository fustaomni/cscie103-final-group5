# METADATA
# title: actions_pin
# description: A GitHub Action's newest stable release past the declared cooldown, pinned to its commit.
package runs.actions_pin

import rego.v1

pin := input.actions_pin

gh_failed if {
	some call in pin.calls
	call.exit_code != 0
}

# METADATA
# title: The pin request is supplied, never assumed
# custom:
#   code: ERR_ACTIONS_PIN_INPUT_MISSING
deny contains denial if {
	not input.actions_pin
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no actions_pin input: an absent request would read as a pin resolved",
	}
}

# METADATA
# title: Exactly one owner/repo is named
# custom:
#   code: ERR_ACTIONS_PIN_NOT_AN_ACTION
deny contains denial if {
	pin.action == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%q is not one owner/repo", [pin.request]),
	}
}

# METADATA
# title: The cooldown is declared
# custom:
#   code: ERR_ACTIONS_PIN_COOLDOWN_UNDECLARED
deny contains denial if {
	pin.action != null
	pin.cooldown_days == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/actions-pin.toml declares no cooldown_days to judge a release's age by",
	}
}

# METADATA
# title: Every gh call succeeded
# custom:
#   code: ERR_ACTIONS_PIN_GH_FAILED
deny contains denial if {
	some call in pin.calls
	call.exit_code != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("gh %s exited %d", [concat(" ", call.args), call.exit_code]),
	}
}

# METADATA
# title: A stable release is at least the cooldown old
# custom:
#   code: ERR_ACTIONS_PIN_NONE_COOLED
deny contains denial if {
	pin.action != null
	pin.cooldown_days != null
	not gh_failed
	pin.cooled_tag == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has no stable release at least %d days old", [pin.action, pin.cooldown_days]),
	}
}

# METADATA
# title: The pinned release names a full commit
# custom:
#   code: ERR_ACTIONS_PIN_UNRESOLVED
deny contains denial if {
	pin.cooled_tag != null
	pin.commit == null
	not gh_failed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s %s resolved to no full commit", [pin.action, pin.cooled_tag]),
	}
}
