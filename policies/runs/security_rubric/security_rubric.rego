# policies/runs/security_rubric/security_rubric.rego
# The security rubric claims the verdict its six properties give (D.22, SEC-007).
package runs.security_rubric

import rego.v1

false_property if {
	some value in input.security_rubric.properties
	value == "FALSE"
}

all_verified if {
	unverified := [value | some value in input.security_rubric.properties; value != "VERIFIED"]
	count(unverified) == 0
}

verdict := "FAIL" if false_property

verdict := "PARTIAL" if {
	not false_property
	input.security_rubric.group_kind != "account"
}

verdict := "COMPLETE" if {
	not false_property
	input.security_rubric.group_kind == "account"
	all_verified
}

verdict := "NOT YET VERIFIED" if {
	not false_property
	input.security_rubric.group_kind == "account"
	not all_verified
}

# METADATA
# title: The rubric claims the verdict its properties give
# custom:
#   code: ERR_SECURITY_RUBRIC_CLAIM
deny contains denial if {
	r := input.security_rubric
	r.claimed != verdict
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the rubric claims {r.claimed} but its properties give {verdict}",
	}
}

# METADATA
# title: The grantees are the groups whose membership was tested
# custom:
#   code: ERR_SECURITY_RUBRIC_GRANTEES
deny contains denial if {
	r := input.security_rubric
	granted := {group | some group in r.grantees}
	tested := {group | some group in r.member_groups}
	granted != tested
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the grantees are not the groups whose membership was tested",
	}
}

# METADATA
# title: Rows and the dashboard are read by both test users
# custom:
#   code: ERR_SECURITY_RUBRIC_USERS
deny contains denial if {
	r := input.security_rubric
	readers := count(r.tested_users)
	readers < 2
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"rows and the dashboard were read by {readers} user, not two",
	}
}
