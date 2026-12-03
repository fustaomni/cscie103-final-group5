# policies/runs/onboarding/onboarding.rego
# A role's machine runs the project toolchain (A.23).
package runs.onboarding

import rego.v1

# METADATA
# title: Every team role is recorded onboarded on every system the flake supports
# custom:
#   code: ERR_ONBOARDING_ROLE_UNRECORDED
deny contains denial if {
	some role in input.onboarding.roles
	some system in input.onboarding.systems
	not is_recorded(role, system)
	said := sprintf("%s is not recorded onboarded on %s", [role, system])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A record cites a CI run by its GitHub Actions run id, never an id a member supplies
# custom:
#   code: ERR_ONBOARDING_RUN_NOT_CI
deny contains denial if {
	some record in input.onboarding.records
	record.run_id != ""
	not regex.match(`^[0-9]+$`, record.run_id)
	said := sprintf("%s cites run %s, which is not a GitHub Actions run id", [record.role, record.run_id])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

is_recorded(role, system) if {
	some record in input.onboarding.records
	record.role == role
	record.platform == system
}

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
