# METADATA
# title: upstream
# description: Another repository is read only as named, and nothing option-shaped reaches git.
package runs.upstream

import rego.v1

# METADATA
# title: The upstream request is supplied, never assumed
# custom:
#   code: ERR_UPSTREAM_INPUT_MISSING
deny contains denial if {
	not input.upstream
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no upstream input: an absent request would read as nothing to refuse",
	}
}

# METADATA
# title: No option-shaped source or ref reaches git
# custom:
#   code: ERR_UPSTREAM_OPTION_SHAPED
deny contains denial if {
	some value in [input.upstream.source, input.upstream.ref]
	startswith(value, "-")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{value} is option-shaped, so it never reaches git",
	}
}
