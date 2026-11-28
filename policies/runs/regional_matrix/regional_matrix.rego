# policies/runs/regional_matrix/regional_matrix.rego
# Each county-scoped reader sees exactly its rows (D.15, SEC-004).
package runs.regional_matrix

import rego.v1

declared(id) if {
	some listed in input.regional_matrix.cases
	listed.case == id
}

# METADATA
# title: Every required regional case is declared
# custom:
#   code: ERR_REGIONAL_CASE_UNDECLARED
deny contains denial if {
	some id in input.regional_matrix.required
	not declared(id)
	said := sprintf("case %s is required but no case declares it", [id])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every regional case names the rows its reader must see
# custom:
#   code: ERR_REGIONAL_CASE_NO_ROWS
deny contains denial if {
	some listed in input.regional_matrix.cases
	listed.expected_rows == ""
	said := sprintf(
		"case %s names reader %s but no expected rows",
		[listed.case, listed.reader],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
