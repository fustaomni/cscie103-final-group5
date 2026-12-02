# policies/runs/quality_routing/quality_routing.rego
# Each rule routes once; a row escaping routing meets the backstop and fails the job (B.25).
package runs.quality_routing

import rego.v1

required_silver := ["NOT_NULL", "CHECK"]

required_gold := ["NOT_NULL", "ASSERTION_TASK"]

required_recorded := ["job_status", "bronze_count", "silver_version", "quarantine_count", "alert"]

# METADATA
# title: Each quality rule has one primary disposition at one enforcement point
# custom:
#   code: ERR_QUALITY_ROUTING_DISPOSITIONS
deny contains denial if {
	m := input.quality_routing
	m.dispositions_per_rule != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each quality rule has one primary disposition at one enforcement point",
	}
}

# METADATA
# title: A bad file is rejected at admit_files, before bronze
# custom:
#   code: ERR_QUALITY_ROUTING_REJECT
deny contains denial if {
	m := input.quality_routing
	m.reject_file_point != "ADMIT_FILES"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an unreadable or mistyped file is rejected at admit_files, before bronze",
	}
}

# METADATA
# title: A row breaking a rule is quarantined at the silver write
# custom:
#   code: ERR_QUALITY_ROUTING_QUARANTINE
deny contains denial if {
	m := input.quality_routing
	m.quarantine_point != "SILVER_WRITE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a row breaking a rule is quarantined at the silver write",
	}
}

# METADATA
# title: Silver carries NOT NULL and CHECK as the routing backstop
# custom:
#   code: ERR_QUALITY_ROUTING_SILVER
deny contains denial if {
	m := input.quality_routing
	m.silver_backstop != required_silver
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver carries NOT NULL and CHECK as the backstop for a routing bug",
	}
}

# METADATA
# title: Row-filtered gold is guarded by NOT NULL and an assertion task
# custom:
#   code: ERR_QUALITY_ROUTING_GOLD
deny contains denial if {
	m := input.quality_routing
	m.gold_backstop != required_gold
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "row-filtered gold is guarded by NOT NULL and an assertion task before publish",
	}
}

# METADATA
# title: A row escaping routing fails the job
# custom:
#   code: ERR_QUALITY_ROUTING_ESCAPED
deny contains denial if {
	m := input.quality_routing
	m.escaped_row != "FAIL_JOB_VERSION_UNCHANGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a row escaping routing fails the job and leaves the silver version unchanged",
	}
}

# METADATA
# title: Each run records its routing outcome
# custom:
#   code: ERR_QUALITY_ROUTING_RECORDED
deny contains denial if {
	m := input.quality_routing
	m.recorded != required_recorded
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each run records job status, bronze count, silver version, quarantine count and alert",
	}
}
