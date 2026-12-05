# policies/runs/enforcement_points/enforcement_points.rego

# METADATA
# title: enforcement points
# description: Every runs.* policy package names a held task or gate that consults it (F.102).
package runs.enforcement_points

import rego.v1

# METADATA
# title: The enforcement points observation is supplied, never assumed
# custom:
#   code: ERR_ENFORCEMENT_POINTS_INPUT_MISSING
deny contains denial if {
	not input.enforcement_points
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no enforcement points input: an absent observation would read as all enforced",
	}
}

# METADATA
# title: Every runs package names at least one enforcement point
# custom:
#   code: ERR_ENFORCEMENT_POINTS_UNDECLARED
deny contains denial if {
	some subject in input.enforcement_points.packages
	not _declared(subject)
	said := $"{subject} declares no enforcement point"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A declared task is one mise.toml defines
# custom:
#   code: ERR_ENFORCEMENT_POINTS_TASK_ABSENT
deny contains denial if {
	some point in input.enforcement_points.points
	point.kind == "task"
	not point.name in input.enforcement_points.tasks
	said := $"{point.package} names task {point.name}, which the repository does not hold"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A declared gate is one check_all.py names
# custom:
#   code: ERR_ENFORCEMENT_POINTS_GATE_ABSENT
deny contains denial if {
	some point in input.enforcement_points.points
	point.kind == "gate"
	not point.name in input.enforcement_points.gates
	said := $"{point.package} names gate {point.name}, which the repository does not hold"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A declared point belongs to a package some policy declares
# custom:
#   code: ERR_ENFORCEMENT_POINTS_PACKAGE_ABSENT
deny contains denial if {
	some point in input.enforcement_points.points
	not point.package in input.enforcement_points.packages
	said := $"{point.package} is declared but no policy under policies/runs holds it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A planned point names a step the plan holds
# custom:
#   code: ERR_ENFORCEMENT_POINTS_STEP_ABSENT
deny contains denial if {
	some point in input.enforcement_points.points
	point.kind == "planned"
	not point.name in input.enforcement_points.steps
	said := $"{point.package} is planned under {point.name}, which the plan does not hold"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

_declared(subject) if {
	some point in input.enforcement_points.points
	point.package == subject
}
