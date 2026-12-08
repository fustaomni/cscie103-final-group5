# policies/runs/gate_command_names/gate_command_names.rego

# METADATA
# title: gate_command_names
# description: Every command-outcome envelope names a task mise.toml declares.
package runs.gate_command_names

import rego.v1

# METADATA
# title: The observation is supplied, never assumed
# custom:
#   code: ERR_GATE_COMMAND_NAMES_INPUT_MISSING
deny contains denial if {
	not input.gate_command_names
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no gate_command_names input: an absent observation would read as nothing to refuse",
	}
}

declared contains name if {
	some name in input.gate_command_names.declared
}

# METADATA
# title: Every envelope command is a task mise.toml declares
# custom:
#   code: ERR_GATE_COMMAND_UNDECLARED
deny contains denial if {
	some use in input.gate_command_names.named
	not declared[use.command]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s announces %s, which mise.toml does not declare", [use.path, use.command]),
	}
}
