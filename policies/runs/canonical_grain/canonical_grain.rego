# policies/runs/canonical_grain/canonical_grain.rego
# One hourly fact, one grain, keys proven by query (B.36).
package runs.canonical_grain

import rego.v1

# METADATA
# title: The canonical fact is fact_energy_hourly
# custom:
#   code: ERR_CANONICAL_GRAIN_TABLE
deny contains denial if {
	m := input.canonical_grain
	m.fact_table != "fact_energy_hourly"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the canonical fact is fact_energy_hourly",
	}
}

# METADATA
# title: The grain is county, is_business, product_type, is_consumption, datetime
# custom:
#   code: ERR_CANONICAL_GRAIN_KEYS
deny contains denial if {
	m := input.canonical_grain
	m.grain != ["county", "is_business", "product_type", "is_consumption", "datetime"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the grain is county, is_business, product_type, is_consumption, datetime",
	}
}

# METADATA
# title: The grain is one row per hour
# custom:
#   code: ERR_CANONICAL_GRAIN_UNIT
deny contains denial if {
	m := input.canonical_grain
	m.grain_unit != "HOUR"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the grain is one row per hour",
	}
}

# METADATA
# title: The fact keys to dim_county, dim_product and dim_date
# custom:
#   code: ERR_CANONICAL_GRAIN_FKS
deny contains denial if {
	m := input.canonical_grain
	m.foreign_keys != ["dim_county", "dim_product", "dim_date"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fact keys to dim_county, dim_product and dim_date",
	}
}

# METADATA
# title: Informational keys are proven by query, never trusted as enforced
# custom:
#   code: ERR_CANONICAL_GRAIN_CONSTRAINTS
deny contains denial if {
	m := input.canonical_grain
	m.key_constraints != "INFORMATIONAL_PROVEN_BY_QUERY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "informational keys are proven by query, never trusted as enforced",
	}
}

# METADATA
# title: The fact holds zero duplicate grain keys
# custom:
#   code: ERR_CANONICAL_GRAIN_DUPLICATES
deny contains denial if {
	m := input.canonical_grain
	m.duplicate_keys != "ZERO"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fact holds zero duplicate grain keys",
	}
}

# METADATA
# title: The fact holds zero orphan foreign keys
# custom:
#   code: ERR_CANONICAL_GRAIN_ORPHANS
deny contains denial if {
	m := input.canonical_grain
	m.orphan_keys != "ZERO"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fact holds zero orphan foreign keys",
	}
}

# METADATA
# title: Energy is summed over eligible segments and hours
# custom:
#   code: ERR_CANONICAL_GRAIN_ENERGY
deny contains denial if {
	m := input.canonical_grain
	m.energy != "SUMMED_OVER_ELIGIBLE_SEGMENTS_AND_HOURS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "energy is summed over eligible segments and hours",
	}
}

# METADATA
# title: The fact is the only gold MERGE target
# custom:
#   code: ERR_CANONICAL_GRAIN_MERGE
deny contains denial if {
	m := input.canonical_grain
	m.merge_target != "ONLY_GOLD_MERGE_TARGET"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the fact is the only gold MERGE target",
	}
}
