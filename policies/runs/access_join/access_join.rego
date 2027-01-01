# policies/runs/access_join/access_join.rego

# METADATA
# title: access_join
# description: A signed-in reader joins exactly one declared county group, never the operators.
package runs.access_join

import rego.v1

# METADATA
# title: The join request is supplied, never assumed
# custom:
#   code: ERR_ACCESS_JOIN_INPUT_MISSING
deny contains denial if {
	not input.access_join
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no access_join input: an absent request would join nothing as allowed",
	}
}

# METADATA
# title: The target and county name groups the bundle declares
# custom:
#   code: ERR_ACCESS_JOIN_UNDECLARED
deny contains denial if {
	input.access_join.declared == false
	said := $"{input.access_join.target} {input.access_join.county} names no declared county group"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The signed-in user and the account groups were read
# custom:
#   code: ERR_ACCESS_JOIN_UNREADABLE
deny contains denial if {
	input.access_join.signed_in == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "databricks current-user me gave no readable answer; sign in with auth:login",
	}
}

# METADATA
# title: The declared group exists in the account
# custom:
#   code: ERR_ACCESS_JOIN_GROUP_MISSING
deny contains denial if {
	input.access_join.declared == true
	input.access_join.group_found == false
	said := $"{input.access_join.group} is declared but no account group holds that name"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The declared reader group exists in the account
# custom:
#   code: ERR_ACCESS_JOIN_READER_MISSING
deny contains denial if {
	input.access_join.declared == true
	input.access_join.reader_found == false
	said := $"{input.access_join.reader} is declared but no account group holds that name"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A person never joins the operators group
# custom:
#   code: ERR_ACCESS_JOIN_OPERATORS
deny contains denial if {
	input.access_join.group != ""
	input.access_join.group == input.access_join.operators
	said := $"{input.access_join.group} is the operators group, which only the run identity joins"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A reader holds one county group, never both
# custom:
#   code: ERR_ACCESS_JOIN_BOTH_COUNTIES
deny contains denial if {
	input.access_join.other in input.access_join.member_of
	said := $"already in {input.access_join.other}: holding both county groups shows no row"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
