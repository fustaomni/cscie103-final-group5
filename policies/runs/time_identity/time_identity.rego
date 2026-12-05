# policies/runs/time_identity/time_identity.rego
# Source hours become UTC with Europe/Tallinn, each change day counted (C.17, SRC-009).
package runs.time_identity

import rego.v1

# METADATA
# title: Times convert with Europe/Tallinn
# custom:
#   code: ERR_TIME_IDENTITY_ZONE
deny contains denial if {
	zone := input.time_identity.zone
	zone != "Europe/Tallinn"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"times convert with {zone}, not Europe/Tallinn",
	}
}

# METADATA
# title: Each change day declares the hours Europe/Tallinn counts
# custom:
#   code: ERR_TIME_IDENTITY_HOURS
deny contains denial if {
	some day in input.time_identity.days
	day.declared != day.counted
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{day.date} has {day.counted} local hours in Europe/Tallinn, not {day.declared}",
	}
}

# METADATA
# title: The repeated local hour is flagged, never resolved without a proven rule
# custom:
#   code: ERR_TIME_IDENTITY_AMBIGUOUS
deny contains denial if {
	input.time_identity.ambiguous != "flag"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the repeated local hour is resolved without a proven rule",
	}
}

# METADATA
# title: An autumn change day is declared
# custom:
#   code: ERR_TIME_IDENTITY_NO_AUTUMN
deny contains denial if {
	not any_autumn
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no autumn change day is declared",
	}
}

any_autumn if {
	some day in input.time_identity.days
	day.autumn
}
