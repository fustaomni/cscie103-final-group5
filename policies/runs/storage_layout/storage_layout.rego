# policies/runs/storage_layout/storage_layout.rego
# Staging, monitored and checkpoint paths stay exclusive to the pipeline (B.24, ING-007).
package runs.storage_layout

import rego.v1

required_volumes := {"staging", "monitored", "checkpoints"}

# METADATA
# title: Tests and CI use the CI catalog, never production
# custom:
#   code: ERR_STORAGE_LAYOUT_CATALOG
deny contains denial if {
	r := input.storage_layout
	not endswith(r.test_catalog, "_ci")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"tests and CI use {r.test_catalog} paths, not {r.test_catalog}_ci",
	}
}

# METADATA
# title: The arrival trigger watches landing
# custom:
#   code: ERR_STORAGE_LAYOUT_WATCHED
deny contains denial if {
	r := input.storage_layout
	r.watched != "landing"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the arrival trigger watches {r.watched}, not landing",
	}
}

# METADATA
# title: The arrival trigger's url ends in the watched folder
# custom:
#   code: ERR_STORAGE_LAYOUT_TRIGGER
deny contains denial if {
	r := input.storage_layout
	not endswith(r.trigger_url, concat("", ["/", r.watched, "/"]))
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the arrival trigger's url {r.trigger_url} does not end in the declared {r.watched}/ folder",
	}
}

# METADATA
# title: Rejected files leave incoming to rejected
# custom:
#   code: ERR_STORAGE_LAYOUT_REJECTED
deny contains denial if {
	r := input.storage_layout
	r.rejected_to != "rejected"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"rejected files leave incoming to {r.rejected_to}, not rejected",
	}
}

# METADATA
# title: Staging, monitored and checkpoints are separate Volumes
# custom:
#   code: ERR_STORAGE_LAYOUT_VOLUMES
deny contains denial if {
	r := input.storage_layout
	some volume in required_volumes
	not volume in r.volumes
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{volume} is not a separate Volume",
	}
}

# METADATA
# title: Only the pipeline principal holds the Volumes
# custom:
#   code: ERR_STORAGE_LAYOUT_HOLDER
deny contains denial if {
	r := input.storage_layout
	some holder in r.holders
	holder != "sp_daily_pipeline"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{holder} holds the monitored and checkpoints Volumes; only sp_daily_pipeline may",
	}
}

# METADATA
# title: Only the daily job references the production monitored path
# custom:
#   code: ERR_STORAGE_LAYOUT_REFERENCE
deny contains denial if {
	r := input.storage_layout
	some ref in r.production_references
	ref != "daily_job"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{ref} references the production monitored path; only the daily job may",
	}
}
