# policies/runs/release/promote/promote.rego

# METADATA
# title: release_promote
# description: A project release tags a promoted main vN, refusing every reason before it moves.
package runs.release.promote

import rego.v1

# METADATA
# title: The release request is supplied, never assumed
# custom:
#   code: ERR_RELEASE_PROMOTE_INPUT_MISSING
deny contains denial if {
	not input.release_promote
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no release_promote input: an absent request would read as a release allowed",
	}
}

# METADATA
# title: The tag is a project version
# custom:
#   code: ERR_RELEASE_PROMOTE_TAG_UNSERIES
deny contains denial if {
	not regex.match(`^v[1-9][0-9]*$`, input.release_promote.tag)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.release_promote.tag} is not a project version (v1, v2, ...)",
	}
}

# METADATA
# title: A project version is tagged once
# custom:
#   code: ERR_RELEASE_PROMOTE_TAG_EXISTS
deny contains denial if {
	input.release_promote.tag_exists == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.release_promote.tag} exists; releases are immutable",
	}
}

# METADATA
# title: A release is made from a clean tree
# custom:
#   code: ERR_RELEASE_PROMOTE_DIRTY
deny contains denial if {
	input.release_promote.clean == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the working tree is dirty, so the release could not be reproduced from its tag",
	}
}

# METADATA
# title: The release judges origin as it now stands
# custom:
#   code: ERR_RELEASE_PROMOTE_UNFETCHED
deny contains denial if {
	input.release_promote.fetched == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin could not be fetched, so main and develop are unknown",
	}
}

# METADATA
# title: develop contains main before it is promoted
# custom:
#   code: ERR_RELEASE_PROMOTE_DEVELOP_BEHIND
deny contains denial if {
	input.release_promote.develop_contains_main == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin/develop lacks origin/main; back-merge with branches:back-merge first",
	}
}

# METADATA
# title: The promotion landed before main is tagged
# custom:
#   code: ERR_RELEASE_PROMOTE_NOT_PROMOTED
deny contains denial if {
	input.release_promote.attempted == true
	input.release_promote.promoted == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin/main does not contain origin/develop after promotion; check the PR",
	}
}
