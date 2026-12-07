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

# Checks 1-5, named as the tally observes them (F.128).
checks := ["fails_closed", "mutants", "enforcement", "in_ci", "canary"]

# An obligation is held to Checks 1-5 once it is done, or once its own proofs are on the branch.
held(o) if o.n in counted

held(o) if o.present

# An obligation meets the checks when it counts and every check holds.
met contains o.n if {
	some o in input.load_bearing_tally.obligations
	o.n in counted
	every check in checks {
		o[check] == true
	}
}

# METADATA
# title: Every obligation held to Checks 1-5 meets each one
# custom:
#   code: ERR_LOAD_BEARING_TALLY_CHECK_FAILED
deny contains denial if {
	some o in input.load_bearing_tally.obligations
	held(o)
	some check in checks
	not o[check] == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("obligation %d (%s %s) fails check %s in %s", [o.n, o.contract, o.stage, check, o.module]),
	}
}

# METADATA
# title: The checked count is the count the policy makes
# custom:
#   code: ERR_LOAD_BEARING_TALLY_CHECK_MISCOUNTED
deny contains denial if {
	input.load_bearing_tally.checked != count(met)
	claimed := input.load_bearing_tally.checked
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the tally claims %d meet checks 1-5, the policy counts %d", [claimed, count(met)]),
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
# title: Every mutation spec a pull request changes is run, and its killers kill
# custom:
#   code: ERR_LOAD_BEARING_TALLY_SPEC_SURVIVED
deny contains denial if {
	some spec in input.load_bearing_tally.changed
	not spec.killed == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the changed mutation spec %s is not killed by its named killers", [spec.path]),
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
