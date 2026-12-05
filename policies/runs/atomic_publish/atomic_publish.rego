# policies/runs/atomic_publish/atomic_publish.rego
# The report is published in one atomic commit, and a retry changes nothing (B.45, PUB-004).
package runs.atomic_publish

import rego.v1

# METADATA
# title: The report is published in one atomic Delta commit
# custom:
#   code: ERR_ATOMIC_PUBLISH_COMMIT
deny contains denial if {
	v := input.atomic_publish
	v.commit != "ONE_ATOMIC_DELTA_COMMIT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the report is published in one atomic Delta commit",
	}
}

# METADATA
# title: A re-check just before the commit finds every bound input unchanged
# custom:
#   code: ERR_ATOMIC_PUBLISH_RECHECK
deny contains denial if {
	v := input.atomic_publish
	v.recheck != "BOUND_INPUTS_UNCHANGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a re-check just before the commit finds every bound input unchanged",
	}
}

# METADATA
# title: The primary publish is CREATE OR REPLACE TABLE AS SELECT
# custom:
#   code: ERR_ATOMIC_PUBLISH_PRIMARY
deny contains denial if {
	v := input.atomic_publish
	v.primary != "CREATE_OR_REPLACE_AS_SELECT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the primary publish is CREATE OR REPLACE TABLE AS SELECT",
	}
}

# METADATA
# title: The fallback is a MERGE on the grain key
# custom:
#   code: ERR_ATOMIC_PUBLISH_FALLBACK
deny contains denial if {
	v := input.atomic_publish
	v.fallback != "MERGE_ON_GRAIN_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fallback is a MERGE on the grain key",
	}
}

# METADATA
# title: A publish never drops then creates, and never removes the filter
# custom:
#   code: ERR_ATOMIC_PUBLISH_FORBIDDEN
deny contains denial if {
	v := input.atomic_publish
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a publish never drops then creates, and never removes the filter",
	}
	some banned in {"DROP_THEN_CREATE", "FILTER_REMOVAL"}
	not banned in v.forbidden
}

# METADATA
# title: A retry of the same publication is a no-op
# custom:
#   code: ERR_ATOMIC_PUBLISH_RETRY
deny contains denial if {
	v := input.atomic_publish
	v.retry != "NO_OP"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a retry of the same publication is a no-op",
	}
}
