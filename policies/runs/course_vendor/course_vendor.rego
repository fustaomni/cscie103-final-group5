# METADATA
# title: course_vendor
# description: Course files are vendored by contents only, from the assignment's own archive, never over other bytes.
package runs.course_vendor

import rego.v1

# METADATA
# title: The vendor plan is supplied, never assumed
# custom:
#   code: ERR_COURSE_INPUT_MISSING
deny contains denial if {
	not input.course_vendor
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no course_vendor input: an absent plan would read as a vendoring allowed",
	}
}

# METADATA
# title: The archive exists
# custom:
#   code: ERR_COURSE_ARCHIVE_MISSING
deny contains denial if {
	object.get(input.course_vendor, "archive_found", false) == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the archive is not a folder here, so nothing can be vendored from it",
	}
}

# METADATA
# title: The archive holds course files
# custom:
#   code: ERR_COURSE_ARCHIVE_EMPTY
deny contains denial if {
	count(object.get(input.course_vendor, "files", [])) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no course files found: an empty manifest would pass on everything",
	}
}

# METADATA
# title: The archive holds the course's Databricks notebook
# custom:
#   code: ERR_COURSE_NOTEBOOK_MISSING
deny contains denial if {
	object.get(input.course_vendor, "notebook_found", false) == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the archive holds no Databricks source notebook, so it is not a course archive",
	}
}

# METADATA
# title: No course file already here holds other bytes
# custom:
#   code: ERR_COURSE_FILE_DIFFERS
deny contains denial if {
	some file in object.get(input.course_vendor, "files", [])
	file.action == "differs"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s holds other bytes than the archive; never overwritten", [file.path]),
	}
}

# METADATA
# title: No course manifest already here says something else
# custom:
#   code: ERR_COURSE_MANIFEST_DIFFERS
deny contains denial if {
	# AN UNOBSERVED MANIFEST IS A REFUSAL: read directly, its absence would deny nothing.
	object.get(input.course_vendor, "manifest", "unobserved") in {"differs", "unobserved"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the course manifest already holds other content; it is never overwritten",
	}
}
