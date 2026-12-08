# policies/runs/report_grain/report_grain.rego
# The full outer reporting grain and its statuses (B.41, PUB-001), decided over report-grain/v1.
package runs.report_grain

import rego.v1

r := input.report_grain

required_key := {"county", "is_business", "product_type", "is_consumption", "datetime"}

required_status := {"MATCHED", "PENDING_ACTUAL", "NO_FORECAST"}

# METADATA
# title: report_published is the full outer join of the fact and the predictions
# custom:
#   code: ERR_REPORT_GRAIN_JOIN
deny contains denial if {
	r.join != "full outer"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "report_published is the full outer join of the fact and the predictions",
	}
}

# METADATA
# title: report_published joins on the observation key only
# custom:
#   code: ERR_REPORT_GRAIN_KEY
deny contains denial if {
	some column in required_key
	not column in r.key
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"report_published joins on the observation key, including {column}",
	}
}

# METADATA
# title: Every report row carries one of the three statuses
# custom:
#   code: ERR_REPORT_GRAIN_STATUS
deny contains denial if {
	some status in required_status
	not status in r.statuses
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"every report row carries a status, including {status}",
	}
}

# METADATA
# title: An error is reported only on MATCHED rows
# custom:
#   code: ERR_REPORT_GRAIN_ERROR
deny contains denial if {
	r.error_on != "MATCHED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an error is reported only on MATCHED rows",
	}
}

# METADATA
# title: A snapshot holds exactly one publication_id
# custom:
#   code: ERR_REPORT_GRAIN_PUBLICATION
deny contains denial if {
	r.publications_per_snapshot != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a snapshot holds exactly one publication_id",
	}
}
