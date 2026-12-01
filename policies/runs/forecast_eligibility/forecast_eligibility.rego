# policies/runs/forecast_eligibility/forecast_eligibility.rego
# When, for what, at what grain, and from which blocks a forecast may be made (E.11).
package runs.forecast_eligibility

import rego.v1

# METADATA
# title: The forecast is made at 11:00 Europe/Tallinn on day D
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_TIME
deny contains denial if {
	m := input.forecast_eligibility
	m.forecast_time != "11:00_EUROPE_TALLINN_ON_DAY_D"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the forecast is made at 11:00 Europe/Tallinn on day D",
	}
}

# METADATA
# title: One forecast is issued per data_block_id
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_ISSUED
deny contains denial if {
	m := input.forecast_eligibility
	m.issued != "ONCE_PER_DATA_BLOCK_ID"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "one forecast is issued per data_block_id",
	}
}

# METADATA
# title: The forecast covers every target hour of local day D+1
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_HORIZON
deny contains denial if {
	m := input.forecast_eligibility
	m.horizon != "EVERY_TARGET_HOUR_OF_LOCAL_DAY_D_PLUS_1"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the forecast covers every target hour of local day D+1",
	}
}

# METADATA
# title: Day D+1 has 23, 24 or 25 hours across DST
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_HOURS
deny contains denial if {
	m := input.forecast_eligibility
	m.horizon_hours != [23, 24, 25]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "day D+1 has 23, 24 or 25 hours across DST",
	}
}

# METADATA
# title: The grain is county, is_business, product_type, is_consumption
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_GRAIN
deny contains denial if {
	m := input.forecast_eligibility
	m.grain != ["county", "is_business", "product_type", "is_consumption"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the grain is county, is_business, product_type, is_consumption",
	}
}

# METADATA
# title: Features use only blocks at or before the forecast's block
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_CUTOFF
deny contains denial if {
	m := input.forecast_eligibility
	m.feature_cutoff != "DATA_BLOCK_ID_AT_OR_BEFORE_FORECAST_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "features use only blocks at or before the forecast's block",
	}
}

# METADATA
# title: The data_block_id is verified for each source file
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_BLOCK
deny contains denial if {
	m := input.forecast_eligibility
	m.block_per_source != "VERIFIED_PER_FILE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the data_block_id is verified for each source file",
	}
}

# METADATA
# title: No day D+1 observation is used as a feature
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_NO_FUTURE
deny contains denial if {
	m := input.forecast_eligibility
	m.day_d_plus_1 != "NEVER_OBSERVED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no day D+1 observation is used as a feature",
	}
}

# METADATA
# title: A late feature fails the as-of replay
# custom:
#   code: ERR_FORECAST_ELIGIBILITY_LATE
deny contains denial if {
	m := input.forecast_eligibility
	m.late_feature != "FAILS_AS_OF_REPLAY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a late feature fails the as-of replay",
	}
}
