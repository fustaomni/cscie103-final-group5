# policies/runs/load_bearing_order/load_bearing_order.rego

# METADATA
# title: load-bearing order
# description: Every obligation is scheduled once, after what it needs, without gaps (F.18).
package runs.load_bearing_order

import rego.v1

# METADATA
# title: The load-bearing order observation is supplied, never assumed
# custom:
#   code: ERR_LOAD_BEARING_ORDER_INPUT_MISSING
deny contains denial if {
	not input.load_bearing_order
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no load-bearing order input: an absent observation would read as a sound order",
	}
}

# METADATA
# title: A prerequisite is scheduled before the step that needs it
# custom:
#   code: ERR_LOAD_BEARING_ORDER_PREREQUISITE_LATE
deny contains denial if {
	some step in input.load_bearing_order.steps
	some needed in step.prerequisites
	needed.scheduled_at != null
	needed.scheduled_at >= step.n
	said := sprintf("step %d (%s) needs %s, scheduled at step %d", [step.n, step.key, needed.key, needed.scheduled_at])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every prerequisite is scheduled by some step
# custom:
#   code: ERR_LOAD_BEARING_ORDER_PREREQUISITE_UNSCHEDULED
deny contains denial if {
	some step in input.load_bearing_order.steps
	some needed in step.prerequisites
	needed.scheduled_at == null
	said := sprintf("step %d (%s) needs %s, which no step schedules", [step.n, step.key, needed.key])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: An obligation is scheduled once
# custom:
#   code: ERR_LOAD_BEARING_ORDER_SCHEDULED_TWICE
deny contains denial if {
	some step in input.load_bearing_order.steps
	count([other | some other in input.load_bearing_order.steps; other.key == step.key]) > 1
	said := sprintf("%s is scheduled more than once", [step.key])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every contract has its PRE, RUN and REL obligation scheduled
# custom:
#   code: ERR_LOAD_BEARING_ORDER_OBLIGATION_MISSING
deny contains denial if {
	some contract in input.load_bearing_order.contracts
	some obligation in ["PRE", "RUN", "REL"]
	key := $"{contract}:{obligation}"
	not key in {step.key | some step in input.load_bearing_order.steps}
	said := $"{contract} has no {obligation} obligation scheduled"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The steps are numbered without a gap
# custom:
#   code: ERR_LOAD_BEARING_ORDER_STEP_GAP
deny contains denial if {
	steps := input.load_bearing_order.steps
	some expected in numbers.range(1, count(steps))
	not expected in {step.n | some step in steps}
	said := $"step {expected} is missing from the numbering"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
