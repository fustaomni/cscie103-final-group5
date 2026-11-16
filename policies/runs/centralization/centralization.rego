# METADATA
# title: centralization
# description: Every capability a sibling has and cscie103 lacks is classified before it is accepted.
package runs.centralization

import rego.v1

# METADATA
# title: The inventory is supplied, never assumed
# custom:
#   code: ERR_CENTRALIZATION_INPUT_MISSING
deny contains denial if {
	not input.centralization
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no centralization input: an absent inventory would read as nothing to classify",
	}
}

# METADATA
# title: Every absent capability is classified
# custom:
#   code: ERR_CENTRALIZATION_UNCLASSIFIED
deny contains denial if {
	some id in input.centralization.unclassified
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{id} is not classified in contracts/centralization.toml",
	}
}
