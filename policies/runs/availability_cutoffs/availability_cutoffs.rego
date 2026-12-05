# policies/runs/availability_cutoffs/availability_cutoffs.rego
# Two declared cutoffs per batch; never file arrival time, never one global cutoff (F.31).
package runs.availability_cutoffs

import rego.v1

required_cutoffs := ["feature_cutoff_block", "reporting_cutoff_block"]

# METADATA
# title: Each batch manifest declares feature_cutoff_block and reporting_cutoff_block
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_DECLARED
deny contains denial if {
	m := input.availability_cutoffs
	m.cutoffs != required_cutoffs
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each batch manifest declares feature_cutoff_block and reporting_cutoff_block",
	}
}

# METADATA
# title: Features are rebuilt as of append-only bronze up to feature_cutoff_block
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_FEATURES
deny contains denial if {
	m := input.availability_cutoffs
	m.features != "AS_OF_BRONZE_TO_FEATURE_CUTOFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "features are rebuilt as of append-only bronze up to feature_cutoff_block",
	}
}

# METADATA
# title: Each source's own availability rule sets its feature cutoff
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_RULE
deny contains denial if {
	m := input.availability_cutoffs
	m.feature_rule != "SOURCE_OWN_RULE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each source's own availability rule sets its feature cutoff",
	}
}

# METADATA
# title: File arrival time never sets a cutoff
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_ARRIVAL
deny contains denial if {
	m := input.availability_cutoffs
	m.arrival_time != "NEVER_USED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "file arrival time never sets a cutoff",
	}
}

# METADATA
# title: Gold merges from silver VERSION AS OF the manifest, never a stream
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_GOLD
deny contains denial if {
	m := input.availability_cutoffs
	m.gold_read != "SILVER_VERSION_AS_OF_MANIFEST"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "gold merges from silver VERSION AS OF the manifest, never a stream",
	}
}

# METADATA
# title: Gold is filtered by reporting_cutoff_block
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_REPORTING
deny contains denial if {
	m := input.availability_cutoffs
	m.reporting_filter != "REPORTING_CUTOFF_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "gold is filtered by reporting_cutoff_block",
	}
}

# METADATA
# title: Corrections to old dates still land in gold
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_CORRECTIONS
deny contains denial if {
	m := input.availability_cutoffs
	m.corrections != "LAND_IN_GOLD"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "corrections to old dates still land in gold",
	}
}

# METADATA
# title: Admission is per source, never one global cutoff
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_ADMISSION
deny contains denial if {
	m := input.availability_cutoffs
	m.admission != "PER_SOURCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admission is per source, never one global cutoff",
	}
}

# METADATA
# title: Eligibility comes from the manifest's per-source silver version and feature cutoff
# custom:
#   code: ERR_AVAILABILITY_CUTOFFS_ELIGIBILITY
deny contains denial if {
	m := input.availability_cutoffs
	m.eligibility != "MANIFEST_SILVER_VERSION_AND_FEATURE_CUTOFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "eligibility comes from the manifest's per-source silver version and feature cutoff",
	}
}
