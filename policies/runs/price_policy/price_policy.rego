# policies/runs/price_policy/price_policy.rego
# GLD-003 (B.38): the non-additive price policy (timeline, page 10).
package runs.price_policy

import rego.v1

# METADATA
# title: An hourly electricity price is one value per hour
# custom:
#   code: ERR_PRICE_POLICY_HOURLY
deny contains denial if {
	m := input.price_policy
	m.hourly_electricity_price != "ONE_VALUE_PER_HOUR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an hourly electricity price is one value per hour",
	}
}

# METADATA
# title: A price is never summed or averaged across segment rows
# custom:
#   code: ERR_PRICE_POLICY_SEGMENTS
deny contains denial if {
	m := input.price_policy
	m.across_segments != "NEVER_SUMMED_OR_AVERAGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a price is never summed or averaged across segment rows",
	}
}

# METADATA
# title: A daily price averages one price per hour of the day
# custom:
#   code: ERR_PRICE_POLICY_DAILY
deny contains denial if {
	m := input.price_policy
	m.daily_electricity_price != "AVG_OF_ONE_PRICE_PER_HOUR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a daily price averages one price per hour of the day",
	}
}

# METADATA
# title: A gas price is taken on its own day, never by fact-row count
# custom:
#   code: ERR_PRICE_POLICY_GAS
deny contains denial if {
	m := input.price_policy
	m.gas_price != "ITS_OWN_DAY_NEVER_BY_ROW_COUNT"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a gas price is taken on its own day, never by fact-row count",
	}
}

# METADATA
# title: Doubling the segments leaves the reported price unchanged
# custom:
#   code: ERR_PRICE_POLICY_DOUBLED
deny contains denial if {
	m := input.price_policy
	m.doubled_segments != "PRICE_UNCHANGED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "doubling the segments leaves the reported price unchanged",
	}
}
