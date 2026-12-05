# policies/runs/load_bearing_tally/load_bearing_tally.rego
# The load-bearing tally is counted from plan:status's own decision (F.121).
package runs.load_bearing_tally

import rego.v1

# An obligation counts when it has steps and plan:status decided every one of them done.
counted contains o.n if {
	some o in input.load_bearing_tally.obligations
	count(o.steps) > 0
	count(o.states) == count(o.steps)
	every s in o.states {
		s == "done"
	}
}

# METADATA
# title: The load-bearing order holds obligations to count
# custom:
#   code: ERR_LOAD_BEARING_TALLY_EMPTY
deny contains denial if {
	count(input.load_bearing_tally.obligations) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the load-bearing order holds no obligation to count",
	}
}

# METADATA
# title: Every obligation is named by a plan step
# custom:
#   code: ERR_LOAD_BEARING_TALLY_UNPLANNED
deny contains denial if {
	some o in input.load_bearing_tally.obligations
	count(o.steps) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d (%s %s) is named by no plan step", [o.n, o.contract, o.stage]),
	}
}

# METADATA
# title: plan:status decided every mapped step
# custom:
#   code: ERR_LOAD_BEARING_TALLY_UNDECIDED
deny contains denial if {
	some o in input.load_bearing_tally.obligations
	count(o.states) != count(o.steps)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d maps to a step plan:status did not decide", [o.n]),
	}
}

# METADATA
# title: The tally is the count the policy makes
# custom:
#   code: ERR_LOAD_BEARING_TALLY_MISCOUNTED
deny contains denial if {
	input.load_bearing_tally.done != count(counted)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the tally claims %d, plan:status decides %d", [input.load_bearing_tally.done, count(counted)]),
	}
}
