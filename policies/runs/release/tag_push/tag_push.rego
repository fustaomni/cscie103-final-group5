# policies/runs/release/tag_push/tag_push.rego

# METADATA
# title: release_tag_push
# description: A release tag held only here is pushed once, and only when main already holds it.
package runs.release.tag_push

import rego.v1

# METADATA
# title: The held tag is supplied, never assumed
# custom:
#   code: ERR_RELEASE_TAG_PUSH_INPUT_MISSING
deny contains denial if {
	not input.release_tag_push
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no release_tag_push input: an absent tag would read as a push allowed",
	}
}

# METADATA
# title: Only a project version is pushed
# custom:
#   code: ERR_RELEASE_TAG_PUSH_UNSERIES
deny contains denial if {
	not regex.match(`^v[1-9][0-9]*$`, input.release_tag_push.tag)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.release_tag_push.tag} is not a project version (v1, v2, ...)",
	}
}

# METADATA
# title: Only a tag this clone holds is pushed
# custom:
#   code: ERR_RELEASE_TAG_PUSH_NOT_LOCAL
deny contains denial if {
	input.release_tag_push.local == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.release_tag_push.tag} is not a tag here, so there is nothing to push",
	}
}

# METADATA
# title: A tag origin already holds is never pushed again
# custom:
#   code: ERR_RELEASE_TAG_PUSH_ON_ORIGIN
deny contains denial if {
	input.release_tag_push.on_origin == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"origin already holds {input.release_tag_push.tag}; releases are immutable",
	}
}

# METADATA
# title: Only a tag main already holds is pushed
# custom:
#   code: ERR_RELEASE_TAG_PUSH_OFF_MAIN
deny contains denial if {
	input.release_tag_push.on_main == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.release_tag_push.tag} is not on origin/main, so it never was a release",
	}
}
