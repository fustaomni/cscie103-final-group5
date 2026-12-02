# policies/runs/correction_winner/correction_winner.rego
# The highest data_block_id wins, corrections replace, as-of reads reproduce (B.29).
package runs.correction_winner

import rego.v1

# METADATA
# title: The winner is the row with the highest data_block_id
# custom:
#   code: ERR_CORRECTION_WINNER_BLOCK
deny contains denial if {
	m := input.correction_winner
	m.winner != "HIGHEST_DATA_BLOCK_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the winner is the row with the highest data_block_id",
	}
}

# METADATA
# title: Rows of one key in one block that disagree are all conflicted, none picked
# custom:
#   code: ERR_CORRECTION_WINNER_SAME_BLOCK
deny contains denial if {
	m := input.correction_winner
	m.same_block != "CONFLICTED_NEVER_PICKED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "rows of one key in one block that disagree are all conflicted, none picked",
	}
}

# METADATA
# title: A late or replayed row never overwrites a newer winner
# custom:
#   code: ERR_CORRECTION_WINNER_LATE
deny contains denial if {
	m := input.correction_winner
	m.late_rows != "NEVER_OVERWRITE_NEWER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a late or replayed row never overwrites a newer winner",
	}
}

# METADATA
# title: A correction replaces the value it corrects, never adds to it
# custom:
#   code: ERR_CORRECTION_WINNER_CORRECTION
deny contains denial if {
	m := input.correction_winner
	m.correction != "REPLACES_VALUE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a correction replaces the value it corrects, never adds to it",
	}
}

# METADATA
# title: An as-of read returns the winner among blocks at or before its cutoff
# custom:
#   code: ERR_CORRECTION_WINNER_AS_OF
deny contains denial if {
	m := input.correction_winner
	m.as_of != "HIGHEST_BLOCK_AT_OR_BEFORE_CUTOFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an as-of read returns the winner among blocks at or before its cutoff",
	}
}

# METADATA
# title: Silver applies the winner with a MERGE only when the incoming block is newer
# custom:
#   code: ERR_CORRECTION_WINNER_APPLY
deny contains denial if {
	m := input.correction_winner
	m.apply != "MERGE_WHEN_NEWER_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "silver applies the winner with a MERGE only when the incoming block is newer",
	}
}
