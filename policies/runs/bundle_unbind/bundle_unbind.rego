# policies/runs/bundle_unbind/bundle_unbind.rego

# METADATA
# title: bundle_unbind
# description: Only a declared schema or volume the plan would recreate is unbound, never deleted.
package runs.bundle_unbind

import rego.v1

unbindable := {"schemas", "volumes"}

allowed_actions := {"recreate", "create"}

shaped(key) if {
	parts := split(key, ".")
	count(parts) == 2
	parts[0] in unbindable
}

declared_as(key) if {
	parts := split(key, ".")
	parts[1] in object.get(input.bundle_unbind.declared, parts[0], [])
}

kinds_naming(name) := {kind |
	some kind, names in input.bundle_unbind.declared
	name in names
}

# METADATA
# title: The unbind request is supplied, never assumed
# custom:
#   code: ERR_BUNDLE_UNBIND_INPUT_MISSING
deny contains denial if {
	not input.bundle_unbind
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bundle_unbind input: an absent request would read as an allowed unbind",
	}
}

# METADATA
# title: The deploy plan was read before anything is unbound
# custom:
#   code: ERR_BUNDLE_UNBIND_PLAN_UNREADABLE
deny contains denial if {
	input.bundle_unbind.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("the %s plan is not readable as data", [input.bundle_unbind.target]),
	}
}

# METADATA
# title: Only a schema or a volume is unbound, named kind.name
# custom:
#   code: ERR_BUNDLE_UNBIND_KIND
deny contains denial if {
	some key in input.bundle_unbind.requested
	not shaped(key)
	said := $"{key} is not schemas.<name> or volumes.<name>: no other resource is unbound"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Only a key the bundle declares for the target is unbound
# custom:
#   code: ERR_BUNDLE_UNBIND_UNDECLARED
deny contains denial if {
	some key in input.bundle_unbind.requested
	shaped(key)
	not declared_as(key)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not declared for %s", [key, input.bundle_unbind.target]),
	}
}

# METADATA
# title: A name the CLI unbinds belongs to one kind alone
# custom:
#   code: ERR_BUNDLE_UNBIND_AMBIGUOUS
deny contains denial if {
	some key in input.bundle_unbind.requested
	shaped(key)
	name := split(key, ".")[1]
	count(kinds_naming(name)) > 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{key} is declared under more than one kind, so its name is ambiguous",
	}
}

# METADATA
# title: Only a key the plan would recreate is unbound
# custom:
#   code: ERR_BUNDLE_UNBIND_NOT_RECREATED
deny contains denial if {
	input.bundle_unbind.readable == true
	target := input.bundle_unbind.target
	some key in input.bundle_unbind.requested
	shaped(key)
	declared_as(key)
	action := object.get(input.bundle_unbind.actions, $"resources.{key}", "unchanged")
	not action in allowed_actions
	said := $"the {target} plan would {action} {key}, not recreate it: unbinding it would orphan it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
