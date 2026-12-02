# policies/runs/onboarding/onboarding.rego
# A role's machine runs the project toolchain (A.23).
package runs.onboarding

import rego.v1

# METADATA
# title: A role is recorded onboarded only by a satisfied nix:contract run
# custom:
#   code: ERR_ONBOARDING_NOT_SATISFIED
deny contains denial if {
	some record in input.onboarding.records
	record.outcome != "satisfied"
	said := sprintf("%s is recorded onboarded, but its nix:contract run was %s", [record.role, record.outcome])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every onboarding record names its platform and its run
# custom:
#   code: ERR_ONBOARDING_RECORD_INCOMPLETE
deny contains denial if {
	some record in input.onboarding.records
	some field in ["platform", "run_id"]
	record[field] == ""
	said := sprintf("%s is recorded onboarded without its %s", [record.role, field])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
