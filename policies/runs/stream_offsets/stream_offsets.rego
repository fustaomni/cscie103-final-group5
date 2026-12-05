# policies/runs/stream_offsets/stream_offsets.rego
# Offsets explained, never forced; an empty batch after OPTIMIZE is tolerated (B.30).
package runs.stream_offsets

import rego.v1

# METADATA
# title: Each stream runs with trigger availableNow
# custom:
#   code: ERR_STREAM_OFFSETS_TRIGGER
deny contains denial if {
	m := input.stream_offsets
	m.trigger != "AVAILABLE_NOW"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each stream runs with trigger availableNow",
	}
}

# METADATA
# title: Silver applies each batch with MERGE in foreachBatch
# custom:
#   code: ERR_STREAM_OFFSETS_WRITE
deny contains denial if {
	m := input.stream_offsets
	m.write != "MERGE_IN_FOREACH_BATCH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver applies each batch with MERGE in foreachBatch",
	}
}

# METADATA
# title: The stream keeps no state between batches
# custom:
#   code: ERR_STREAM_OFFSETS_STATE
deny contains denial if {
	m := input.stream_offsets
	m.state != "STATELESS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the stream keeps no state between batches",
	}
}

# METADATA
# title: A stateless stream declares no event-time watermark
# custom:
#   code: ERR_STREAM_OFFSETS_WATERMARK
deny contains denial if {
	m := input.stream_offsets
	m.watermark != "NONE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a stateless stream declares no event-time watermark",
	}
}

# METADATA
# title: Offsets are recorded and explained against DESCRIBE HISTORY
# custom:
#   code: ERR_STREAM_OFFSETS_RECORDED
deny contains denial if {
	m := input.stream_offsets
	m.offsets != "RECORDED_AGAINST_DESCRIBE_HISTORY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "offsets are recorded and explained against DESCRIBE HISTORY",
	}
}

# METADATA
# title: A stream is never forced to one table version
# custom:
#   code: ERR_STREAM_OFFSETS_VERSION
deny contains denial if {
	m := input.stream_offsets
	m.version != "NEVER_FORCED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a stream is never forced to one table version",
	}
}

# METADATA
# title: An empty batch after OPTIMIZE is tolerated
# custom:
#   code: ERR_STREAM_OFFSETS_OPTIMIZE
deny contains denial if {
	m := input.stream_offsets
	m.optimize != "EMPTY_BATCH_TOLERATED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an empty batch after OPTIMIZE is tolerated",
	}
}

# METADATA
# title: Each source has its own checkpoint
# custom:
#   code: ERR_STREAM_OFFSETS_CHECKPOINT
deny contains denial if {
	m := input.stream_offsets
	m.checkpoint != "ONE_PER_SOURCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each source has its own checkpoint",
	}
}

# METADATA
# title: The streaming source is append-only
# custom:
#   code: ERR_STREAM_OFFSETS_SOURCE
deny contains denial if {
	m := input.stream_offsets
	m.source != "APPEND_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the streaming source is append-only",
	}
}
