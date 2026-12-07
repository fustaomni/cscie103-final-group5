# policies/runs/refresh_runs/refresh_runs.rego
# The dashboard refreshes daily, proven by three unattended periodic runs (D.28, BI-004).
package runs.refresh_runs

import rego.v1

# METADATA
# title: Three unattended scheduled runs prove the daily refresh
# custom:
#   code: ERR_REFRESH_RUNS_COUNT
deny contains denial if {
	r := input.refresh_runs
	r.unattended_runs < 3
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "three unattended scheduled runs must prove the daily refresh",
	}
}

# METADATA
# title: Each proving run is a PERIODIC trigger
# custom:
#   code: ERR_REFRESH_RUNS_TRIGGER
deny contains denial if {
	r := input.refresh_runs
	r.trigger != "PERIODIC"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each proving run must be a PERIODIC trigger, never a manual run",
	}
}

# METADATA
# title: The dashboard task is the daily job's last task
# custom:
#   code: ERR_REFRESH_RUNS_POSITION
deny contains denial if {
	r := input.refresh_runs
	r.dashboard_task != "LAST"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the dashboard task must be the daily job's last task",
	}
}

# METADATA
# title: An upstream failure runs no refresh
# custom:
#   code: ERR_REFRESH_RUNS_FAILURE
deny contains denial if {
	r := input.refresh_runs
	r.upstream_failure != "NO_REFRESH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an upstream failure must run no refresh",
	}
}

# METADATA
# title: The tile keeps the last good batch after a failure
# custom:
#   code: ERR_REFRESH_RUNS_TILE
deny contains denial if {
	r := input.refresh_runs
	r.tile_on_failure != "LAST_GOOD_BATCH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the tile must keep the last good batch after a failure",
	}
}
