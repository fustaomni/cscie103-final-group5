# policies/runs/source_evidence/source_evidence.rego
# Every admitted source has its whole evidence chain before its ingestion (C.18, SRC-010).
package runs.source_evidence

import rego.v1

# METADATA
# title: Every admitted source has an evidence row
# custom:
#   code: ERR_SOURCE_EVIDENCE_NO_ROW
deny contains denial if {
	some chain in input.source_evidence.sources
	not chain.present
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{chain.source} has no evidence row",
	}
}

# METADATA
# title: Every link of an admitted source's evidence chain is filled
# custom:
#   code: ERR_SOURCE_EVIDENCE_LINK
deny contains denial if {
	some chain in input.source_evidence.sources
	some link in chain.missing
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{chain.source} has no {link} link in its evidence chain",
	}
}
