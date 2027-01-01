# policies/runs/test_weakening/test_weakening.rego
# A test is never weakened silently (F.19, GOV-002).
package runs.test_weakening

import rego.v1

declared(found) if {
	some exception in input.test_weakening.exceptions
	exception.kind == found.kind
	exception.target == found.target
}

live(found) if {
	some exception in input.test_weakening.exceptions
	exception.kind == found.kind
	exception.target == found.target
	exception.expires >= input.test_weakening.today
}

lasting(found) if {
	some exception in input.test_weakening.exceptions
	exception.kind == found.kind
	exception.target == found.target
	exception.expires > input.test_weakening.today
}

# METADATA
# title: A weakened test is declared in contracts/test-exceptions.toml
# custom:
#   code: ERR_TEST_WEAKENED_UNDECLARED
deny contains denial if {
	some found in input.test_weakening.found
	not declared(found)
	said := $"{found.kind} {found.target} weakens the tests and no exception declares it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A test exception is honoured only until it expires
# custom:
#   code: ERR_TEST_EXCEPTION_EXPIRED
deny contains denial if {
	some found in input.test_weakening.found
	declared(found)
	not live(found)
	said := $"{found.kind} {found.target} is declared only by an exception that has expired"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A test exception a range relies on lasts past today, UTC
# custom:
#   code: ERR_TEST_EXCEPTION_EXPIRING
deny contains denial if {
	some found in input.test_weakening.found
	live(found)
	not lasting(found)
	said := $"{found.kind} {found.target} relies on an exception that lapses at the end of {input.test_weakening.today} UTC: renew it in contracts/test-exceptions.toml before CI judges it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A range is judged with the policy at its base
# custom:
#   code: ERR_TEST_WEAKENING_POLICY_NOT_BASE
deny contains denial if {
	input.test_weakening.policy_ref != input.test_weakening.base
	said := $"the range was judged with the policy at {input.test_weakening.policy_ref}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
