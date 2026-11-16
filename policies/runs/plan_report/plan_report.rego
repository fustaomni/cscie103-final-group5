# METADATA
# title: plan_report
# description: A report reads one recorded moment whole, or says why it cannot.
package runs.plan_report

import rego.v1

# METADATA
# title: The report observation is supplied, never assumed
# custom:
#   code: ERR_PLAN_REPORT_INPUT_MISSING
deny contains denial if {
	not input.plan_report
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no plan_report input: an absent observation would read as an empty plan",
	}
}

# METADATA
# title: A report needs a recorded observation to read
# custom:
#   code: ERR_PLAN_REPORT_NO_RECORD
deny contains denial if {
	input.plan_report.record == ""
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no observation recorded yet: run mise run run plan:status",
	}
}

# METADATA
# title: A record that cannot name its moment is never read against today's plan
# custom:
#   code: ERR_PLAN_REPORT_RECORD_UNREADABLE
deny contains denial if {
	input.plan_report.record != ""
	input.plan_report.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.plan_report.record} is {input.plan_report.detail}: run plan:status",
	}
}

# METADATA
# title: A record is read only against the plan it was observed with
# custom:
#   code: ERR_PLAN_REPORT_PLAN_DIFFERS
deny contains denial if {
	input.plan_report.readable == true
	input.plan_report.plan_matches == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.plan_report.record}: {input.plan_report.detail}",
	}
}
