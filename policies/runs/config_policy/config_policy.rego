# policies/runs/config_policy/config_policy.rego

# METADATA
# title: config_policy
# description: pyproject.toml still holds the selection, exclusions and strictness declared.
package runs.config_policy

import rego.v1

# METADATA
# title: The configuration observation is supplied, never assumed
# custom:
#   code: ERR_CONFIG_INPUT_MISSING
deny contains denial if {
	not input.config
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no config input: an absent observation would read as configuration intact",
	}
}

# METADATA
# title: A configuration that cannot be read judges nothing
# custom:
#   code: ERR_CONFIG_UNREADABLE
deny contains denial if {
	input.config.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the configuration could not be read: {input.config.detail}",
	}
}

# METADATA
# title: Every declared rule family stays selected
# custom:
#   code: ERR_CONFIG_SELECTION_NARROWED
deny contains denial if {
	narrowed := [code | some code in input.config.expected_select; not code in input.config.select]
	count(narrowed) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"ruff no longer selects: {concat(", ", narrowed)}",
	}
}

# METADATA
# title: No rule is ignored for every file
# custom:
#   code: ERR_CONFIG_RULE_IGNORED
deny contains denial if {
	ignored := [code | some code in input.config.ignore; not code in input.config.expected_ignore]
	count(ignored) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"ruff ignores everywhere: {concat(", ", ignored)}; exempt per file, with a reason",
	}
}

# METADATA
# title: No path is excluded beyond what is declared
# custom:
#   code: ERR_CONFIG_EXCLUSION_WIDENED
deny contains denial if {
	ruff := [path | some path in input.config.ruff_exclude; not path in input.config.expected_ruff_exclude]
	mypy := [path | some path in input.config.mypy_exclude; not path in input.config.expected_mypy_exclude]
	wider := array.concat(ruff, mypy)
	count(wider) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"excluded beyond the declaration: {concat(", ", wider)}",
	}
}

# METADATA
# title: mypy runs strict
# custom:
#   code: ERR_CONFIG_NOT_STRICT
deny contains denial if {
	input.config.expected_strict == true
	input.config.strict != true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "mypy's strict is off, relaxing every check it implies",
	}
}

# METADATA
# title: Every declared fail-closed flag stays on
# custom:
#   code: ERR_CONFIG_FLAG_RELAXED
deny contains denial if {
	relaxed := [flag | some flag in input.config.expected_flags; object.get(input.config.flags, flag, false) != true]
	count(relaxed) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"mypy flags no longer on: {concat(", ", relaxed)}",
	}
}

# METADATA
# title: Every declared error code stays enabled
# custom:
#   code: ERR_CONFIG_ERROR_CODE_DROPPED
deny contains denial if {
	dropped := [code | some code in input.config.expected_error_codes; not code in input.config.error_codes]
	count(dropped) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"mypy error codes no longer enabled: {concat(", ", dropped)}",
	}
}
