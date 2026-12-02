# policies/runs/parser_parity/parser_parity.rego
# The Python and Spark parsers agree on every typed row of the shared fixture (B.22, ING-009).
package runs.parser_parity

import rego.v1

supported := {
	"delimiter", "quote", "escape", "header", "encoding",
	"multiline", "null_value", "timestamp_format", "decimal",
}

required_cases := {
	"empty_fields", "quoted_commas", "embedded_quotes", "embedded_newlines",
	"bom", "negative_decimals", "dst_times",
}

# METADATA
# title: The two parsers differ on no row
# custom:
#   code: ERR_PARSER_PARITY_DIFFERS
deny contains denial if {
	r := input.parser_parity
	some row in r.differences
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the Python and Spark parsers differ on source row {row}",
	}
}

# METADATA
# title: Every dialect option is a supported one
# custom:
#   code: ERR_PARSER_PARITY_OPTION
deny contains denial if {
	r := input.parser_parity
	some option in object.keys(r.dialect)
	not option in supported
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the dialect option {option} is outside the supported list",
	}
}

# METADATA
# title: The parsers are compared as typed records
# custom:
#   code: ERR_PARSER_PARITY_UNTYPED
deny contains denial if {
	r := input.parser_parity
	not r.typed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the parsers are compared as text, not as typed records",
	}
}

# METADATA
# title: The parsers are compared by source_row_number
# custom:
#   code: ERR_PARSER_PARITY_KEY
deny contains denial if {
	r := input.parser_parity
	r.compared_by != "source_row_number"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the parsers are compared by {r.compared_by}, not source_row_number",
	}
}

# METADATA
# title: The shared fixture covers every declared case
# custom:
#   code: ERR_PARSER_PARITY_CASE
deny contains denial if {
	r := input.parser_parity
	some case in required_cases
	not case in r.cases
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the shared fixture lacks the {case} case",
	}
}
