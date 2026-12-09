# policies/runs/clone_port/clone_port.rego

# METADATA
# title: Clone port policy
# description: Work is carried only onto a base the rewritten history still holds (D.643).
package runs.clone_port

import rego.v1

porting := input.clone_port

# METADATA
# title: The checkout must be observed
# custom:
#   code: ERR_CLONE_PORT_INPUT_MISSING
deny contains denial if {
	not porting.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the checkout was not observed",
	}
}

# METADATA
# title: Every base has a rewritten counterpart
# custom:
#   code: ERR_CLONE_PORT_UNMAPPED
deny contains denial if {
	some carried in porting.carried
	carried.rewritten == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s: base %s has no rewritten counterpart", [carried.branch, carried.base]),
	}
}

# METADATA
# title: No branch the fresh clone holds with other content is carried unless asked (D.676)
# custom:
#   code: ERR_CLONE_PORT_DIVERGED
deny contains denial if {
	some carried in porting.carried
	carried.held == "diverged"
	carried.replaces == null
	not porting.carry_diverged
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{carried.branch}: the fresh clone holds it with other content",
	}
}

# METADATA
# title: Every carried branch has a fork point the old checkout recorded (D.681)
# custom:
#   code: ERR_CLONE_PORT_NO_FORK_POINT
deny contains denial if {
	some carried in porting.carried
	carried.fork_point == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{carried.branch}: no fork point in the reflog of origin/develop or develop",
	}
}
