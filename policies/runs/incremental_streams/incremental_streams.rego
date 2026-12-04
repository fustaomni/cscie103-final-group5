# policies/runs/incremental_streams/incremental_streams.rego
# Seven Enefit streams run incrementally by availableNow and MERGE, proven five ways (B.28, SLV-004).
package runs.incremental_streams

import rego.v1

required_proofs := ["initial", "rerun_adds_zero", "new_batch_only", "correction", "failure_replay"]

# METADATA
# title: Every stream runs with trigger availableNow
# custom:
#   code: ERR_INCREMENTAL_STREAMS_TRIGGER
deny contains denial if {
	s := input.incremental_streams
	s.trigger != "availableNow"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every stream must run with trigger availableNow",
	}
}

# METADATA
# title: All seven Enefit sources stream incrementally
# custom:
#   code: ERR_INCREMENTAL_STREAMS_COUNT
deny contains denial if {
	s := input.incremental_streams
	s.streams != 7
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "all seven Enefit sources must stream incrementally",
	}
}

# METADATA
# title: Each source keeps its own checkpoint
# custom:
#   code: ERR_INCREMENTAL_STREAMS_CHECKPOINT
deny contains denial if {
	s := input.incremental_streams
	s.checkpoint != "PER_SOURCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each source must keep its own checkpoint",
	}
}

# METADATA
# title: Every stream writes by MERGE in foreachBatch
# custom:
#   code: ERR_INCREMENTAL_STREAMS_WRITE
deny contains denial if {
	s := input.incremental_streams
	s.write_mode != "MERGE_FOREACH_BATCH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every stream must write by MERGE in foreachBatch",
	}
}

# METADATA
# title: A stateless MERGE stream carries no event-time watermark
# custom:
#   code: ERR_INCREMENTAL_STREAMS_WATERMARK
deny contains denial if {
	s := input.incremental_streams
	s.watermark != "NONE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a stateless MERGE stream must carry no event-time watermark",
	}
}

# METADATA
# title: All five incremental proofs are declared
# custom:
#   code: ERR_INCREMENTAL_STREAMS_PROOFS
deny contains denial if {
	s := input.incremental_streams
	s.proofs != required_proofs
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "all five incremental proofs must be declared",
	}
}
