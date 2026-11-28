# policies/runs/source_approval/source_approval.rego
# Every Enefit source is approved before ingestion code (C.16, SRC-001 to SRC-007).
package runs.source_approval

import rego.v1

approved(source) if {
	some approval in input.source_approval.approvals
	approval.source == source
	approval.approved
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
	said := sprintf("an ingestion change touches %s, which is not approved", [source])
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
	said := sprintf("an ingestion change touches %s, whose schema hash is missing", [source])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Each of the seven sources is declared in contracts/source-approvals.toml
# custom:
#   code: ERR_SOURCE_UNDECLARED
deny contains denial if {
	some source in input.source_approval.expected
	not declared(source)
	said := sprintf("%s is one of the seven sources, but no approval declares it", [source])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
