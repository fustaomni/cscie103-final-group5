# policies/runs/host_attribution/host_attribution.rego

# METADATA
# title: host attribution
# description: The host shows only the attribution the repository declares (D.686).
package runs.host_attribution

import rego.v1

people contains lower(person) if {
	some person in input.host_attribution.declared_people
}

keys contains lower(key) if {
	some key in input.host_attribution.declared_keys
}

# METADATA
# title: The host attribution observation is supplied, never assumed
# custom:
#   code: ERR_HOST_ATTRIBUTION_INPUT_MISSING
deny contains denial if {
	not input.host_attribution
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no host attribution input: an absent observation would read as nothing shown",
	}
}

# METADATA
# title: Every contributor the host lists is declared
# custom:
#   code: ERR_HOST_ATTRIBUTION_CONTRIBUTOR_UNDECLARED
deny contains denial if {
	some login in input.host_attribution.contributors
	not lower(login) in people
	said := $"contributor {login} is not declared"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A commit a pull-request ref keeps carries only declared trailers
# custom:
#   code: ERR_HOST_ATTRIBUTION_KEPT_TRAILER
deny contains denial if {
	some kept in input.host_attribution.kept
	some key in kept.trailers
	not lower(key) in keys
	said := $"{kept.where} keeps a commit carrying the undeclared trailer {key}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A text the host shows carries only declared trailers
# custom:
#   code: ERR_HOST_ATTRIBUTION_TEXT_TRAILER
deny contains denial if {
	some text in input.host_attribution.texts
	some key in text.trailers
	not lower(key) in keys
	said := $"{text.where} text carries the undeclared trailer {key}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
