# policies/runs/machine_mode/machine_mode.rego

# METADATA
# title: machine_mode
# description: A machine's mise mode is one its checkout declares, in a miserc this task owns (D.434).
package runs.machine_mode

import rego.v1

# METADATA
# title: The mode selection is supplied, never assumed
# custom:
#   code: ERR_MACHINE_MODE_INPUT_MISSING
deny contains denial if {
	not input.machine_mode
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no machine_mode input: an absent selection would read as a selected mode",
	}
}

# METADATA
# title: Only a mode the checkout declares is selected
# custom:
#   code: ERR_MACHINE_MODE_UNDECLARED
deny contains denial if {
	selection := input.machine_mode
	not selection.mode in selection.modes
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{selection.mode} is not a mode this checkout declares as a tracked mise config",
	}
}

# METADATA
# title: A miserc this task did not write is never overwritten
# custom:
#   code: ERR_MACHINE_MODE_FOREIGN
deny contains denial if {
	selection := input.machine_mode
	selection.foreign
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{selection.miserc} holds a selection machine:mode did not write",
	}
}

# METADATA
# title: An allowed selection is written
# custom:
#   code: ERR_MACHINE_MODE_UNWRITTEN
deny contains denial if {
	selection := input.machine_mode
	selection.mode in selection.modes
	not selection.foreign
	not selection.written
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"machine:mode did not write {selection.miserc}",
	}
}
