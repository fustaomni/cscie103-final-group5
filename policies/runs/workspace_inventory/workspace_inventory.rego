# policies/runs/workspace_inventory/workspace_inventory.rego

# METADATA
# title: Workspace inventory policy
# description: The shared workspace is read through list and get verbs alone, judged before a call.
# entrypoint: true
package runs.workspace_inventory

# A DEFAULT-DENY ALLOWLIST (F.177): workspace:inventory names every command it would run, and
# this refuses any verb that is not a list or a get before the first one runs.

import rego.v1

# METADATA
# title: Every command reads
# description: Only a list or get verb runs; any other verb could change what teammates deployed.
# custom:
#   code: ERR_WORKSPACE_INVENTORY_VERB_WRITE
deny contains denial if {
	some command in input.workspace_inventory.commands
	not regex.match(`^(list|get)(-|$)`, command.verb)
	line := command.line
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"databricks {line} is not a read: only list and get verbs run here",
	}
}

# METADATA
# title: The workspace:inventory request is present
# description: Without it the rule above judges nothing, and an empty judgement reads as a pass.
# custom:
#   code: ERR_WORKSPACE_INVENTORY_INPUT_MISSING
deny contains denial if {
	not input.workspace_inventory
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no workspace_inventory request was supplied, so no rule judged the commands",
	}
}
