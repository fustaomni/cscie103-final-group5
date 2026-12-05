# policies/runs/staging_validation/staging_validation.rego
# A staging attempt is published only on an all-true verdict row (B.43, PUB-003).
package runs.staging_validation

import rego.v1

# METADATA
# title: Only the job identity writes report_staging
# custom:
#   code: ERR_STAGING_VALIDATION_STAGER
deny contains denial if {
	v := input.staging_validation
	v.stager != "JOB_IDENTITY_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "only the job identity writes report_staging",
	}
}

# METADATA
# title: Each attempt is bound to its manifest, fingerprints and security hash
# custom:
#   code: ERR_STAGING_VALIDATION_BINDING
deny contains denial if {
	v := input.staging_validation
	required := {"manifest_id", "gold_fingerprint", "predictions_fingerprint", "security_contract_hash"}
	unbound := required - {b | some b in v.bound_to}
	count(unbound) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each attempt is bound to its manifest, fingerprints and security hash",
	}
}

# METADATA
# title: The verdict row holds all eight checks
# custom:
#   code: ERR_STAGING_VALIDATION_VERDICT
deny contains denial if {
	v := input.staging_validation
	checks := {
		"grain_unique", "gold_fp_match", "predictions_fp_match", "result_equivalent",
		"lineage_consistent", "dispositions_current", "admission_complete", "access_intact",
	}
	unchecked := checks - {c | some c in v.checks}
	count(unchecked) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the verdict row holds all eight checks",
	}
}

# METADATA
# title: Only an all-true verdict is published
# custom:
#   code: ERR_STAGING_VALIDATION_PUBLISH
deny contains denial if {
	v := input.staging_validation
	v.publish_when != "EVERY_VERDICT_TRUE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "only an all-true verdict is published",
	}
}

# METADATA
# title: Any false check rejects the attempt
# custom:
#   code: ERR_STAGING_VALIDATION_OTHERWISE
deny contains denial if {
	v := input.staging_validation
	v.otherwise != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "any false check rejects the attempt",
	}
}
