# policies/runs/gold_robustness/gold_robustness.rego
# GLD-005 (B.40): gold robustness and replays (timeline, page 8).
package runs.gold_robustness

import rego.v1

# METADATA
# title: A re-run of day N gives the same row counts
# custom:
#   code: ERR_GOLD_ROBUSTNESS_RERUN
deny contains denial if {
	m := input.gold_robustness
	m.rerun_same_day != "SAME_ROW_COUNTS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a re-run of day N gives the same row counts",
	}
}

# METADATA
# title: Day N+1 adds only new rows
# custom:
#   code: ERR_GOLD_ROBUSTNESS_NEXT_DAY
deny contains denial if {
	m := input.gold_robustness
	m.next_day != "ONLY_NEW_ROWS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "day N+1 adds only new rows",
	}
}

# METADATA
# title: Duplicate input rows are dropped on the business key
# custom:
#   code: ERR_GOLD_ROBUSTNESS_DUPLICATE
deny contains denial if {
	m := input.gold_robustness
	m.duplicate_input != "DROPPED_ON_BUSINESS_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "duplicate input rows are dropped on the business key",
	}
}

# METADATA
# title: A changed replay updates gold with no duplicate keys
# custom:
#   code: ERR_GOLD_ROBUSTNESS_CHANGED
deny contains denial if {
	m := input.gold_robustness
	m.changed_replay != "UPDATES_WITHOUT_DUPLICATE_KEYS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a changed replay updates gold with no duplicate keys",
	}
}

# METADATA
# title: The gold MERGE run twice leaves gold unchanged
# custom:
#   code: ERR_GOLD_ROBUSTNESS_TWICE
deny contains denial if {
	m := input.gold_robustness
	m.merge_twice != "UNCHANGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the gold MERGE run twice leaves gold unchanged",
	}
}

# METADATA
# title: mergeSchema is off on every write
# custom:
#   code: ERR_GOLD_ROBUSTNESS_SCHEMA
deny contains denial if {
	m := input.gold_robustness
	m.merge_schema != "OFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "mergeSchema is off on every write",
	}
}

# METADATA
# title: An undeclared new column fails bronze
# custom:
#   code: ERR_GOLD_ROBUSTNESS_COLUMN
deny contains denial if {
	m := input.gold_robustness
	m.undeclared_column != "BRONZE_FAILS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an undeclared new column fails bronze",
	}
}

# METADATA
# title: Two corrections replayed in either file order give identical silver
# custom:
#   code: ERR_GOLD_ROBUSTNESS_ORDER
deny contains denial if {
	m := input.gold_robustness
	m.correction_order != "IDENTICAL_SILVER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "two corrections replayed in either file order give identical silver",
	}
}

# METADATA
# title: A same-block tie with different values goes to silver_quarantine
# custom:
#   code: ERR_GOLD_ROBUSTNESS_TIE
deny contains denial if {
	m := input.gold_robustness
	m.same_block_tie != "QUARANTINED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a same-block tie with different values goes to silver_quarantine",
	}
}
