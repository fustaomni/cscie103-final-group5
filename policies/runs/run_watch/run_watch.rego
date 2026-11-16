# policies/runs/run_watch/run_watch.rego

# METADATA
# title: run_watch
# description: A detached run is read back only from a state that was observed (D.428).
package runs.run_watch

import rego.v1

# METADATA
# title: The state is supplied, never assumed
# custom:
#   code: ERR_RUN_WATCH_INPUT_MISSING
deny contains denial if {
	not input.run_watch
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no run_watch input: an absent state would read as a finished run",
	}
}
