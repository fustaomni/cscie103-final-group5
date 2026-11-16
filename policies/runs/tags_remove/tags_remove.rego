# METADATA
# title: tags_remove
# description: A stray tag is removed from origin and read back before here; a record never (D.347).
package runs.tags_remove

import rego.v1

removal := input.tags_remove

unverified contains "origin could not be read back" if removal.read_back == false

unverified contains $"origin still holds {name}" if {
	some name in removal.kept
}

# METADATA
# title: The removal evidence is supplied, never assumed
# custom:
#   code: ERR_TAGS_REMOVE_INPUT_MISSING
deny contains denial if {
	not input.tags_remove
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no tags_remove input: absent evidence would read as nothing to refuse",
	}
}

# METADATA
# title: At least one tag is named
# custom:
#   code: ERR_TAGS_REMOVE_NOTHING_NAMED
deny contains denial if {
	count(removal.tags) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no tag was named: usage is tags:remove <tag>... [--yes]",
	}
}

# METADATA
# title: The only option is --yes
# custom:
#   code: ERR_TAGS_REMOVE_OPTION_UNKNOWN
deny contains denial if {
	some option in removal.options
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{option} is not an option; the only one is --yes",
	}
}

# METADATA
# title: Origin's tags were read before anything is removed
# custom:
#   code: ERR_TAGS_REMOVE_ORIGIN_UNREAD
deny contains denial if {
	removal.origin_listed == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("origin could not be read, so nothing is removed: %v", [removal.error]),
	}
}

# METADATA
# title: A release is never removed
# custom:
#   code: ERR_TAGS_REMOVE_RELEASE
deny contains denial if {
	some tag in removal.tags
	tag.records_job_run
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is a release: its message records the job run it exports", [tag.name]),
	}
}

# METADATA
# title: An archive is never removed
# custom:
#   code: ERR_TAGS_REMOVE_ARCHIVE
deny contains denial if {
	some tag in removal.tags
	tag.archive_prefixed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s records a retirement branches:retire made", [tag.name]),
	}
}

# METADATA
# title: Every named tag exists here or on origin
# custom:
#   code: ERR_TAGS_REMOVE_UNKNOWN
deny contains denial if {
	some tag in removal.tags
	not tag.here
	not tag.on_origin
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is neither here nor on origin", [tag.name]),
	}
}

# METADATA
# title: A tag on origin is read here before it is removed
# custom:
#   code: ERR_TAGS_REMOVE_NOT_HERE
deny contains denial if {
	some tag in removal.tags
	tag.on_origin
	not tag.here
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is only on origin; fetch it so its message can be read first", [tag.name]),
	}
}

# METADATA
# title: Origin no longer holds a removed tag before any is removed here
# custom:
#   code: ERR_TAGS_REMOVE_UNVERIFIED
deny contains denial if {
	some reason in unverified
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{reason} after the push; nothing here was touched",
	}
}
