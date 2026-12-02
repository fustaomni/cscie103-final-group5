# policies/runs/row_filter/row_filter.rego
# The published report keeps its approved county row filter (D.17, SEC-002).
package runs.row_filter

import rego.v1

# METADATA
# title: The filter parameter has the filtered column's type
# custom:
#   code: ERR_ROW_FILTER_TYPE
deny contains denial if {
	f := input.row_filter
	f.parameter_type != f.column_type
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{f.function} takes {f.parameter_type} but {f.column} is {f.column_type}",
	}
}

# METADATA
# title: The filter is applied on county
# custom:
#   code: ERR_ROW_FILTER_COLUMN
deny contains denial if {
	f := input.row_filter
	f.column != "county"
	some table in f.tables
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{table} is filtered on {f.column}, not county",
	}
}

# METADATA
# title: report_published carries the row filter
# custom:
#   code: ERR_ROW_FILTER_UNFILTERED
deny contains denial if {
	not "report_published" in input.row_filter.tables
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "report_published carries no row filter",
	}
}

# METADATA
# title: A changed filter body carries a new contract version
# custom:
#   code: ERR_ROW_FILTER_VERSION
deny contains denial if {
	f := input.row_filter
	f.digest != f.version
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the row filter changed without a new contract version: body sha256 {f.digest}, declared {f.version}",
	}
}
