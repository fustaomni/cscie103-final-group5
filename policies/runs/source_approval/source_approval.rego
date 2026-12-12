# policies/runs/source_approval/source_approval.rego
# Every Enefit source is approved before ingestion code (C.16, SRC-001 to SRC-007).
package runs.source_approval

import rego.v1

approved(source) if {
	some approval in input.source_approval.approvals
	approval.source == source
	approval.state == "APPROVED"
}

declared(source) if {
	some approval in input.source_approval.approvals
	approval.source == source
}

# METADATA
# title: An ingestion change touches only approved sources
# custom:
#   code: ERR_SOURCE_NOT_APPROVED
deny contains denial if {
	some source in input.source_approval.touched
	not approved(source)
	said := $"an ingestion change touches {source}, which is not approved"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A source an ingestion change touches carries its schema hash
# custom:
#   code: ERR_SOURCE_SCHEMA_HASH_MISSING
deny contains denial if {
	some source in input.source_approval.touched
	some approval in input.source_approval.approvals
	approval.source == source
	approval.schema_hash == ""
	said := $"an ingestion change touches {source}, whose schema hash is missing"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Each of the seven sources is declared in contracts/source-approvals.toml
# custom:
#   code: ERR_SOURCE_UNDECLARED
deny contains denial if {
	some source in input.source_approval.expected
	not declared(source)
	said := $"{source} is one of the seven sources, but no approval declares it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A run stages at least one source under landing
# custom:
#   code: ERR_SOURCE_STAGE_EMPTY
deny contains denial if {
	input.source_approval.at_run
	count(input.source_approval.touched) == 0
	said := "a run stages no source under landing, so it would ingest nothing"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
