# policies/runs/obligation_plan/obligation_plan.rego
# Every obligation of the load-bearing order is a plan step (F.27).
package runs.obligation_plan

import rego.v1

# METADATA
# title: The load-bearing order holds obligations to plan
# custom:
#   code: ERR_OBLIGATION_PLAN_EMPTY
deny contains denial if {
	count(input.obligation_plan.obligations) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the load-bearing order holds no obligation to plan",
	}
}

# METADATA
# title: Every obligation is named by a plan step
# custom:
#   code: ERR_OBLIGATION_PLAN_UNPLANNED
deny contains denial if {
	some o in input.obligation_plan.obligations
	count(o.steps) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d (%s %s) is named by no plan step", [o.n, o.contract, o.stage]),
	}
}

# METADATA
# title: Every mapped step is a step the plan holds
# custom:
#   code: ERR_OBLIGATION_PLAN_ABSENT
deny contains denial if {
	some o in input.obligation_plan.obligations
	some s in o.absent
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d maps to %s, a step the plan does not hold", [o.n, s]),
	}
}

# METADATA
# title: A mapped step whose title names an obligation names this one
# custom:
#   code: ERR_OBLIGATION_PLAN_MISLABELED
deny contains denial if {
	some o in input.obligation_plan.obligations
	some s in o.mislabeled
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d maps to %s, whose title names another obligation", [o.n, s]),
	}
}

# METADATA
# title: The mapping names only obligations the order holds
# custom:
#   code: ERR_OBLIGATION_PLAN_STRAY
deny contains denial if {
	some n in input.obligation_plan.strays
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the mapping names obligation {n}, which the order does not hold",
	}
}

# METADATA
# title: Every step whose title names an obligation is mapped to it
# custom:
#   code: ERR_OBLIGATION_PLAN_UNTRACED
deny contains denial if {
	some s in input.obligation_plan.untraced
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"plan step {s} names an obligation the mapping does not map to it",
	}
}
