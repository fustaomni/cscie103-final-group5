# policies/runs/code_scanning/code_scanning.rego

# METADATA
# title: code_scanning
# description: A pull request's open code scanning alerts are read, never assumed, and each blocking one is named.
package runs.code_scanning

import rego.v1

blocking_security := {"critical", "high"}

blocking(alert) if alert.severity == "error"

blocking(alert) if alert.security_severity in blocking_security

# METADATA
# title: The code scanning request is supplied, never assumed
# custom:
#   code: ERR_CODE_SCANNING_INPUT_MISSING
deny contains denial if {
	not input.code_scanning
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no code_scanning input: an absent request would read as no alerts",
	}
}

# METADATA
# title: gh api answered with the pull request's alerts and the answer parsed
# custom:
#   code: ERR_CODE_SCANNING_UNREADABLE
deny contains denial if {
	input.code_scanning.readable == false
	said := "gh api gave no answer that parses as the code scanning alerts on pull request %d"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, [input.code_scanning.pull]),
	}
}

# METADATA
# title: A pull request carries no open error or high-severity code scanning alert
# custom:
#   code: ERR_CODE_SCANNING_ALERT_OPEN
deny contains denial if {
	some alert in input.code_scanning.alerts
	blocking(alert)
	said := "%s alert %d (%s, %s) is open at %s:%d: %s"
	facts := [alert.tool, alert.number, alert.rule, alert.severity, alert.path, alert.line, alert.description]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf(said, facts),
	}
}
