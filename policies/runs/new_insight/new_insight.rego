# policies/runs/new_insight/new_insight.rego
# The new insight and its one extension, as the deck may claim them (F.44, REL-004).
package runs.new_insight

import rego.v1

# METADATA
# title: The insight is a within-hour Spearman correlation
# custom:
#   code: ERR_NEW_INSIGHT_STATISTIC
deny contains denial if {
	v := input.new_insight
	v.statistic != "SPEARMAN_WITHIN_HOUR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the insight is a within-hour Spearman correlation",
	}
}

# METADATA
# title: The insight is framed as descriptive, never causal
# custom:
#   code: ERR_NEW_INSIGHT_FRAMING
deny contains denial if {
	v := input.new_insight
	v.framing != "DESCRIPTIVE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the insight is framed as descriptive, never causal",
	}
}

# METADATA
# title: Its interval is a 95% day-block bootstrap
# custom:
#   code: ERR_NEW_INSIGHT_INTERVAL
deny contains denial if {
	v := input.new_insight
	v.interval != "DAY_BLOCK_BOOTSTRAP_95"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "its interval is a 95% day-block bootstrap",
	}
}

# METADATA
# title: The insight is reproduced from its saved query and batch_id
# custom:
#   code: ERR_NEW_INSIGHT_REPRODUCED
deny contains denial if {
	v := input.new_insight
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the insight is reproduced from its saved query and batch_id",
	}
	some needed in {"saved_query", "batch_id"}
	not needed in v.reproduced_by
}

# METADATA
# title: The extension is the next-day imbalance risk
# custom:
#   code: ERR_NEW_INSIGHT_EXTENSION
deny contains denial if {
	v := input.new_insight
	v.extension != "NEXT_DAY_IMBALANCE_RISK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the extension is the next-day imbalance risk",
	}
}

# METADATA
# title: The extension adds exactly one gold table
# custom:
#   code: ERR_NEW_INSIGHT_GOLD_TABLES
deny contains denial if {
	v := input.new_insight
	v.new_gold_tables != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the extension adds exactly one gold table",
	}
}
