# policies/runs/headers/headers.rego

# METADATA
# title: headers
# description: Every authored file opens with its own path, or sits on a baseline that shrinks.
package runs.headers

import rego.v1

# METADATA
# title: The headers observation is supplied, never assumed
# custom:
#   code: ERR_HEADERS_INPUT_MISSING
deny contains denial if {
	not input.headers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no headers input: an absent observation would read as every file named",
	}
}

# METADATA
# title: A declaration that cannot be read judges nothing
# custom:
#   code: ERR_HEADERS_UNREADABLE
deny contains denial if {
	input.headers.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the declaration could not be read: {input.headers.detail}",
	}
}

# METADATA
# title: An authored file opens with its own path
# custom:
#   code: ERR_HEADERS_MISSING_PATH
deny contains denial if {
	count(input.headers.missing) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"name the path in the first 3 lines of: {concat(", ", input.headers.missing)}",
	}
}

# METADATA
# title: A baseline entry that names its path leaves the baseline
# custom:
#   code: ERR_HEADERS_BASELINE_STALE
deny contains denial if {
	count(input.headers.stale) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"remove from the header baseline, no longer offending: {concat(", ", input.headers.stale)}",
	}
}
