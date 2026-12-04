# policies/runs/snapshot_manifest/snapshot_manifest.rego
# One manifest per batch, read by version; a stale snapshot is never published (F.30).
package runs.snapshot_manifest

import rego.v1

required_order := ["ingest_silver", "manifest", "dispositions", "gold_merge"]

required_records := ["bronze", "silver", "quarantine"]

required_readers := ["dispositions", "gold_merge", "features"]

# METADATA
# title: The manifest is written after ingest_silver and before its readers
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_ORDER
deny contains denial if {
	m := input.snapshot_manifest
	m.order != required_order
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the manifest is written after ingest_silver, before its readers",
	}
}

# METADATA
# title: The manifest records the bronze, silver and quarantine versions
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_RECORDS
deny contains denial if {
	m := input.snapshot_manifest
	m.records != required_records
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the manifest records the bronze, silver and quarantine versions",
	}
}

# METADATA
# title: Dispositions, gold_merge and features read through the manifest
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_READERS
deny contains denial if {
	m := input.snapshot_manifest
	m.readers != required_readers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "dispositions, gold_merge and features read only the manifest's versions",
	}
}

# METADATA
# title: Every reader pins its table with VERSION AS OF
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_READ_MODE
deny contains denial if {
	m := input.snapshot_manifest
	m.read_mode != "VERSION_AS_OF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every reader pins its table with VERSION AS OF",
	}
}

# METADATA
# title: The verifier checks exactly one manifest per batch
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_SCOPE
deny contains denial if {
	m := input.snapshot_manifest
	m.verify_scope != "ONE_MANIFEST"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the verifier checks exactly one manifest per batch",
	}
}

# METADATA
# title: A version that does not match the manifest is rejected
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_MISMATCH
deny contains denial if {
	m := input.snapshot_manifest
	m.mismatch != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a version that does not match the manifest is rejected",
	}
}

# METADATA
# title: A snapshot from another batch is rejected
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_FOREIGN
deny contains denial if {
	m := input.snapshot_manifest
	m.foreign_snapshot != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a snapshot from another batch is rejected",
	}
}

# METADATA
# title: A stale snapshot is never published
# custom:
#   code: ERR_SNAPSHOT_MANIFEST_STALE
deny contains denial if {
	m := input.snapshot_manifest
	m.stale_publish != "REJECTED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a stale snapshot is never published",
	}
}
