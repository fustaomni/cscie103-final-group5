# METADATA
# title: deps_merge
# description: Every open dependency update is listed, then merged or left open (D.349).
package runs.deps_merge

import rego.v1

sweep := input.deps_merge

accounted(number) if number in sweep.merged

accounted(number) if {
	some item in sweep.left
	item.number == number
}

# METADATA
# title: The sweep's evidence is supplied, never assumed
# custom:
#   code: ERR_DEPS_MERGE_INPUT_MISSING
deny contains denial if {
	not input.deps_merge
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deps_merge input: absent evidence would read as nothing to refuse",
	}
}

# METADATA
# title: The open dependency updates were listed
# custom:
#   code: ERR_DEPS_MERGE_LIST_UNREAD
deny contains denial if {
	sweep.listed == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the open pull requests could not be listed, so none is reported open or merged",
	}
}

# METADATA
# title: Every listed update was merged or left open
# custom:
#   code: ERR_DEPS_MERGE_UNACCOUNTED
deny contains denial if {
	sweep.listed == true
	some number in sweep.updates
	not accounted(number)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"update #{number} was listed but neither merged nor left open",
	}
}
