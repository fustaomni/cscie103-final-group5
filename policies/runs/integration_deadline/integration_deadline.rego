# policies/runs/integration_deadline/integration_deadline.rego
# The integration deadline and each artifact's provenance (F.32, INT-009).
package runs.integration_deadline

import rego.v1

# METADATA
# title: The integration gate closes at 19:00
# custom:
#   code: ERR_INTEGRATION_DEADLINE_TIME
deny contains denial if {
	v := input.integration_deadline
	v.gate_time != "19:00"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the integration gate closes at 19:00",
	}
}

# METADATA
# title: The integration gate is kept in America/New_York time
# custom:
#   code: ERR_INTEGRATION_DEADLINE_ZONE
deny contains denial if {
	v := input.integration_deadline
	v.gate_zone != "America/New_York"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the integration gate is kept in America/New_York time",
	}
}

# METADATA
# title: Every required artifact is named before the gate
# custom:
#   code: ERR_INTEGRATION_DEADLINE_ARTIFACTS
deny contains denial if {
	v := input.integration_deadline
	some needed in {"model_version", "scoring_task", "dashboard_queries"}
	not needed in v.required_artifacts
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every required artifact is named before the gate",
	}
}

# METADATA
# title: Each run record stores its commit, model version and query hashes
# custom:
#   code: ERR_INTEGRATION_DEADLINE_RECORD
deny contains denial if {
	v := input.integration_deadline
	some kept in {"commit", "model_version", "query_hashes"}
	not kept in v.run_record_stores
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each run record stores its commit, model version and query hashes",
	}
}

# METADATA
# title: Every artifact predates the run that uses it
# custom:
#   code: ERR_INTEGRATION_DEADLINE_CUTOFF
deny contains denial if {
	v := input.integration_deadline
	v.artifact_cutoff != "BEFORE_STARTED_AT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every artifact predates the run that uses it",
	}
}

# METADATA
# title: An artifact that arrives late is first used by the next run
# custom:
#   code: ERR_INTEGRATION_DEADLINE_LATE
deny contains denial if {
	v := input.integration_deadline
	v.late_artifact_used != "NEXT_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an artifact that arrives late is first used by the next run",
	}
}
