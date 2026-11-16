# policies/runs/claims_audit/claims_audit.rego

# METADATA
# title: claims_audit
# description: Every pillar and claim is credited only with its evidence (D.292).
package runs.claims_audit

import rego.v1

# METADATA
# title: The claims audit is supplied, never assumed
# custom:
#   code: ERR_CLAIMS_INPUT_MISSING
deny contains denial if {
	not input.claims_audit
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no claims_audit input: an absent audit would read as every credit earned",
	}
}

# METADATA
# title: Every credit has its evidence
# custom:
#   code: ERR_CLAIMS_UNEVIDENCED
deny contains denial if {
	some finding in input.claims_audit.findings
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{finding.code} {finding.subject}: {finding.detail}",
	}
}
