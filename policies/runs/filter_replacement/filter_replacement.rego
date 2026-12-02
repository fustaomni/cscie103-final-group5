# policies/runs/filter_replacement/filter_replacement.rego
# Replacing the row-filter function keeps its owner, grants, tables and rows (D.25, SEC-010).
package runs.filter_replacement

import rego.v1

required_reruns := {"a", "b", "c", "k", "l"}

# METADATA
# title: No test user sees more rows after the replacement
# custom:
#   code: ERR_FILTER_REPLACEMENT_ROWS
deny contains denial if {
	r := input.filter_replacement
	some user, after in r.rows_after
	after > r.rows_before[user]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{user} sees {after} rows after the replacement, more than {r.rows_before[user]} before",
	}
}

# METADATA
# title: The replaced function keeps its owner
# custom:
#   code: ERR_FILTER_REPLACEMENT_OWNER
deny contains denial if {
	r := input.filter_replacement
	r.owner_after != r.owner_before
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the function's owner changed from {r.owner_before} to {r.owner_after}",
	}
}

# METADATA
# title: The replaced function's grants are re-applied
# custom:
#   code: ERR_FILTER_REPLACEMENT_GRANTS
deny contains denial if {
	r := input.filter_replacement
	not r.grants_reapplied
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the replaced function's grants were not re-applied",
	}
}

# METADATA
# title: The row filter stays on all three tables
# custom:
#   code: ERR_FILTER_REPLACEMENT_TABLES
deny contains denial if {
	r := input.filter_replacement
	n := count(r.tables)
	n < 3
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the row filter is on {n} tables after the replacement, not all three",
	}
}

# METADATA
# title: Tests a, b, c, k and l are rerun after the replacement
# custom:
#   code: ERR_FILTER_REPLACEMENT_RERUN
deny contains denial if {
	r := input.filter_replacement
	some t in required_reruns
	not t in r.reran
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"test {t} was not rerun after the replacement",
	}
}
