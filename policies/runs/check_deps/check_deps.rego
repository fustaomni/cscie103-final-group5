# METADATA
# title: check_deps
# description: No package in uv.lock has a known vulnerability, as osv-scanner reports it.
package runs.check_deps

import rego.v1

# METADATA
# title: The scan is supplied, never assumed
# custom:
#   code: ERR_DEPS_SCAN_INPUT_MISSING
deny contains denial if {
	not input.check_deps
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no check_deps input: an absent scan would read as nothing to refuse",
	}
}

# METADATA
# title: No scanned package has a known vulnerability
# custom:
#   code: ERR_DEPS_VULNERABLE
deny contains denial if {
	some finding in input.check_deps.findings
	ids := concat(", ", finding.ids)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{finding.name} {finding.version} ({finding.ecosystem}) is affected by {ids}",
	}
}
