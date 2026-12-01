# policies/runs/bundle_names/bundle_names.rego

# METADATA
# title: bundle_names
# description: A bundle resource takes its catalog and schema from variables, never literals.
package runs.bundle_names

import rego.v1

# METADATA
# title: The observation is supplied, never assumed
# custom:
#   code: ERR_BUNDLE_NAMES_INPUT_MISSING
deny contains denial if {
	not input.bundle_names
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bundle_names input: an absent observation would read as nothing to refuse",
	}
}

# METADATA
# title: A catalog or schema name is a bundle substitution, never a literal
# custom:
#   code: ERR_BUNDLE_NAME_HARDCODED
deny contains denial if {
	some use in input.bundle_names.uses
	not contains(use.value, "${")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s:%d hardcodes %s %s", [use.path, use.line, use.field, use.value]),
	}
}
