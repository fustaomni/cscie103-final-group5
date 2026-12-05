# policies/runs/extended_gold/extended_gold.rego
# The extended gold energy-price data product (B.39, GLD-004), decided over extended-gold/v1.
package runs.extended_gold

import rego.v1

m := input.extended_gold

# METADATA
# title: The extension is the one table gold_energy_price_hourly
# custom:
#   code: ERR_EXTENDED_GOLD_TABLE
deny contains denial if {
	m.table != "gold_energy_price_hourly"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the extension is the one table gold_energy_price_hourly",
	}
}

# METADATA
# title: Its grain is county x hour
# custom:
#   code: ERR_EXTENDED_GOLD_GRAIN
deny contains denial if {
	m.grain != "COUNTY_X_HOUR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "its grain is county x hour",
	}
}

# METADATA
# title: Energy is summed over segments
# custom:
#   code: ERR_EXTENDED_GOLD_ENERGY
deny contains denial if {
	m.energy != "SUM_OVER_SEGMENTS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "energy is summed over segments",
	}
}

# METADATA
# title: Each hour carries that hour's one price
# custom:
#   code: ERR_EXTENDED_GOLD_PRICE
deny contains denial if {
	m.price != "THE_HOURS_ONE_PRICE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each hour carries that hour's one price",
	}
}

# METADATA
# title: It is built only from the existing gold fact and silver prices
# custom:
#   code: ERR_EXTENDED_GOLD_SOURCES
deny contains denial if {
	m.built_from != "EXISTING_GOLD_FACT_AND_SILVER_PRICES"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "it is built only from the existing gold fact and silver prices",
	}
}

# METADATA
# title: It keeps the same county row filter
# custom:
#   code: ERR_EXTENDED_GOLD_ROW_FILTER
deny contains denial if {
	m.row_filter != "SAME_COUNTY_ROW_FILTER"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "it keeps the same county row filter",
	}
}

# METADATA
# title: It keeps the same two group grants
# custom:
#   code: ERR_EXTENDED_GOLD_GRANTS
deny contains denial if {
	m.grants != "SAME_TWO_GROUP_GRANTS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "it keeps the same two group grants, so no new access path",
	}
}

# METADATA
# title: The change adds only its table's code and one job task
# custom:
#   code: ERR_EXTENDED_GOLD_SCOPE
deny contains denial if {
	m.change_scope != "ITS_TABLE_CODE_AND_ONE_JOB_TASK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the change adds only its table's code and one job task",
	}
}

# METADATA
# title: Existing tables' content fingerprints do not change
# custom:
#   code: ERR_EXTENDED_GOLD_FINGERPRINTS
deny contains denial if {
	m.existing_fingerprints != "UNCHANGED_ON_NEXT_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "existing tables' content fingerprints do not change on the next run",
	}
}

# METADATA
# title: Its chart is added without editing other datasets
# custom:
#   code: ERR_EXTENDED_GOLD_CHART
deny contains denial if {
	m.chart != "ADDED_WITHOUT_EDITING_OTHER_DATASETS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "its chart is added without editing other datasets",
	}
}
