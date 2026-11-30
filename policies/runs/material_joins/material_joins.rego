# policies/runs/material_joins/material_joins.rego
# Each material join keeps its declared type, unmatched policy and row rule (C.19, SRC-008).
package runs.material_joins

import rego.v1

# METADATA
# title: A material join is left or inner
# custom:
#   code: ERR_MATERIAL_JOINS_TYPE
deny contains denial if {
	some join in input.material_joins.joins
	not join.type in {"left", "inner"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{join.name} declares an {join.type} join, not left or inner",
	}
}

# METADATA
# title: Unmatched keys are retained, quarantined or excluded
# custom:
#   code: ERR_MATERIAL_JOINS_UNMATCHED
deny contains denial if {
	some join in input.material_joins.joins
	not join.unmatched in {"retain", "quarantine", "exclude"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{join.name} declares unmatched policy {join.unmatched}, not retain, quarantine or exclude",
	}
}

# METADATA
# title: The row-count rule follows the join type and unmatched policy
# custom:
#   code: ERR_MATERIAL_JOINS_ROWS
deny contains denial if {
	some join in input.material_joins.joins
	want := expected_rows(join)
	join.row_count != want
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{join.name} is an {join.type} join, so its rows total {want}, not {join.row_count}",
	}
}

# METADATA
# title: The prices join tolerates no unmatched key
# custom:
#   code: ERR_MATERIAL_JOINS_PRICES_UNMATCHED
deny contains denial if {
	some join in input.material_joins.joins
	join.name == "prices"
	join.unmatched_limit != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"prices allows {join.unmatched_limit} unmatched keys, not 0",
	}
}

expected_rows(join) := "original" if {
	join.type == "left"
	join.unmatched == "retain"
}

expected_rows(join) := "retained_plus_excluded" if {
	join.type == "inner"
}
