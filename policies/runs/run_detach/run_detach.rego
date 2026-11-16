# policies/runs/run_detach/run_detach.rego

# METADATA
# title: run_detach
# description: Only a declared task is started detached, and a declared task is started (D.428).
package runs.run_detach

import rego.v1

# METADATA
# title: The launch is supplied, never assumed
# custom:
#   code: ERR_RUN_DETACH_INPUT_MISSING
deny contains denial if {
	not input.run_detach
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no run_detach input: an absent launch would read as a started task",
	}
}

# METADATA
# title: Only a declared task is started
# custom:
#   code: ERR_RUN_DETACH_UNDECLARED
deny contains denial if {
	run := input.run_detach
	not run.declared
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{run.task} is not a task this repository declares, so it was not started",
	}
}

# METADATA
# title: A declared task is started
# custom:
#   code: ERR_RUN_DETACH_UNSTARTED
deny contains denial if {
	run := input.run_detach
	run.declared
	run.pid == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{run.task} is declared, but no process was started for it",
	}
}
