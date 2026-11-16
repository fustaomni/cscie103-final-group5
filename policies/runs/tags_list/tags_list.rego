# METADATA
# title: tags_list
# description: Tags are reported only when both sides were read (D.346).
package runs.tags_list

import rego.v1

# METADATA
# title: The tags evidence is supplied, never assumed
# custom:
#   code: ERR_TAGS_LIST_INPUT_MISSING
deny contains denial if {
	not input.tags_list
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no tags_list input: absent evidence would read as nothing to refuse",
	}
}

# METADATA
# title: This repository's tags were read
# custom:
#   code: ERR_TAGS_LIST_LOCAL_UNREAD
deny contains denial if {
	not input.tags_list.local_listed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("this repository's tags could not be read: %v", [input.tags_list.error]),
	}
}

# METADATA
# title: Origin's tags were read, so none is reported absent that is only unknown
# custom:
#   code: ERR_TAGS_LIST_ORIGIN_UNREAD
deny contains denial if {
	input.tags_list.local_listed
	not input.tags_list.origin_listed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("origin could not be read, so its tags are unknown, not absent: %v", [input.tags_list.error]),
	}
}
