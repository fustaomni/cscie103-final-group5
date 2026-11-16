# policies/runs/template/release/release.rego

# METADATA
# title: template_release
# description: A template release tags a promoted main, refusing every reason before it moves.
package runs.template.release

import rego.v1

# METADATA
# title: The release request is supplied, never assumed
# custom:
#   code: ERR_TEMPLATE_RELEASE_INPUT_MISSING
deny contains denial if {
	not input.template_release
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no template_release input: an absent request would read as a release allowed",
	}
}

# METADATA
# title: The tag is a template version
# custom:
#   code: ERR_TEMPLATE_RELEASE_TAG_UNSERIES
deny contains denial if {
	not regex.match(`^template-v[1-9][0-9]*$`, input.template_release.tag)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_release.tag} is not a template version (template-v1, ...)",
	}
}

# METADATA
# title: A template version is tagged once
# custom:
#   code: ERR_TEMPLATE_RELEASE_TAG_EXISTS
deny contains denial if {
	input.template_release.tag_exists == true
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{input.template_release.tag} exists; releases are immutable",
	}
}

# METADATA
# title: A release is made from a clean tree
# custom:
#   code: ERR_TEMPLATE_RELEASE_DIRTY
deny contains denial if {
	input.template_release.clean == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the working tree is dirty, so the release could not be reproduced from its tag",
	}
}

# METADATA
# title: The release judges origin as it now stands
# custom:
#   code: ERR_TEMPLATE_RELEASE_UNFETCHED
deny contains denial if {
	input.template_release.fetched == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin could not be fetched, so main and develop are unknown",
	}
}

# METADATA
# title: develop contains main before it is promoted
# custom:
#   code: ERR_TEMPLATE_RELEASE_DEVELOP_BEHIND
deny contains denial if {
	input.template_release.develop_contains_main == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin/develop lacks origin/main; back-merge with branches:back-merge first",
	}
}

# METADATA
# title: The promotion landed before main is tagged
# custom:
#   code: ERR_TEMPLATE_RELEASE_NOT_PROMOTED
deny contains denial if {
	input.template_release.attempted == true
	input.template_release.promoted == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "origin/main does not contain origin/develop after promotion; check the PR",
	}
}
