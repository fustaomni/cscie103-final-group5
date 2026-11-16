# METADATA
# title: course_files
# description: Committed course manifests are present and generated, and staged course files match their pins.
package runs.course_files

import rego.v1

# METADATA
# title: The course files observation is supplied, never assumed
# custom:
#   code: ERR_COURSE_FILES_INPUT_MISSING
deny contains denial if {
	not input.course_files
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no course_files input: an absent observation would read as every course file intact",
	}
}

# METADATA
# title: Every course manifest reads through its contract
# custom:
#   code: ERR_COURSE_MANIFEST_UNREADABLE
deny contains denial if {
	some judged in input.course_files.manifests
	judged.readable == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s does not read as a course manifest", [judged.path]),
	}
}

# METADATA
# title: Every course manifest is what course:vendor writes
# custom:
#   code: ERR_COURSE_MANIFEST_EDITED
deny contains denial if {
	some judged in input.course_files.manifests
	judged.readable == true
	judged.generated == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s is not what course:vendor writes; regenerate it, never edit it", [judged.path]),
	}
}

# METADATA
# title: No committed course manifest is dropped
# custom:
#   code: ERR_COURSE_MANIFEST_DROPPED
deny contains denial if {
	some path in input.course_files.dropped
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path} is committed but gone from the working tree",
	}
}

# METADATA
# title: A staged archive holds every file it pins
# custom:
#   code: ERR_COURSE_STAGED_FILE_MISSING
deny contains denial if {
	some judged in input.course_files.manifests
	some path in judged.missing
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path} is missing from its staged archive",
	}
}

# METADATA
# title: A staged course file matches its pin
# custom:
#   code: ERR_COURSE_STAGED_FILE_EDITED
deny contains denial if {
	some judged in input.course_files.manifests
	some path in judged.differing
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{path} differs from what the course shipped",
	}
}
