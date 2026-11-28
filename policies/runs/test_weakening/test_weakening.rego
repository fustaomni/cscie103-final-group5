# policies/runs/test_weakening/test_weakening.rego
# A test is never weakened silently (F.19, GOV-002).
package runs.test_weakening

import rego.v1

declared(target) if {
	some exception in input.test_weakening.exceptions
	exception.target == target
}

live(target) if {
	some exception in input.test_weakening.exceptions
	exception.target == target
	exception.expires >= input.test_weakening.today
}

# METADATA
# title: A weakened proof has a declared exception
# custom:
#   code: ERR_TEST_WEAKENED_UNDECLARED
deny contains denial if {
	some weakening in input.test_weakening.weakenings
	not declared(weakening.target)
	said := sprintf("%s %s is weakened with no declared exception", [weakening.kind, weakening.target])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A weakening's exception has not expired
# custom:
#   code: ERR_TEST_WEAKENED_EXPIRED
deny contains denial if {
	some weakening in input.test_weakening.weakenings
	declared(weakening.target)
	not live(weakening.target)
	said := sprintf("the exception for %s expired before %s", [weakening.target, input.test_weakening.today])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
