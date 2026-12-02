# policies/runs/first_publication/first_publication.rego
# The first publication is bootstrapped securely: filter bound, checked, probed (D.18, SEC-003).
package runs.first_publication

import rego.v1

required_checks := ["row_filters", "udf_signature", "grants"]

required_states := ["AUTO_VERIFIED", "MANUAL_VERIFIED", "SECURITY_INCOMPLETE", "SECURITY_HOLD"]

# METADATA
# title: report_published is created empty with its row filter in the same DDL
# custom:
#   code: ERR_FIRST_PUBLICATION_CREATE
deny contains denial if {
	p := input.first_publication
	p.table_created != "EMPTY_WITH_FILTER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "report_published must be created empty with its row filter in the same DDL",
	}
}

# METADATA
# title: The bootstrap checks row_filters, the UDF signature and the grants
# custom:
#   code: ERR_FIRST_PUBLICATION_CHECKS
deny contains denial if {
	p := input.first_publication
	p.binding_checks != required_checks
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the bootstrap must check row_filters, the UDF signature and the grants",
	}
}

# METADATA
# title: A missing or wrong binding fails the bootstrap before any grant
# custom:
#   code: ERR_FIRST_PUBLICATION_BINDING
deny contains denial if {
	p := input.first_publication
	p.binding_failure != "FAIL_BEFORE_GRANT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a missing or wrong binding must fail the bootstrap before any grant",
	}
}

# METADATA
# title: Both probe principals read 0 rows right after the grant
# custom:
#   code: ERR_FIRST_PUBLICATION_PROBE
deny contains denial if {
	p := input.first_publication
	p.probe_rows_after_grant != 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "both probe principals must read 0 rows right after the grant",
	}
}

# METADATA
# title: A new snapshot starts NOT_PROBED, never inferred from publication
# custom:
#   code: ERR_FIRST_PUBLICATION_INITIAL
deny contains denial if {
	p := input.first_publication
	p.initial_state != "NOT_PROBED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a new snapshot must start NOT_PROBED, never inferred from publication",
	}
}

# METADATA
# title: A probed batch ends in one of the four security states
# custom:
#   code: ERR_FIRST_PUBLICATION_STATES
deny contains denial if {
	p := input.first_publication
	p.security_states != required_states
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a probed batch must end in one of the four security states",
	}
}
