# policies/runs/freeze_exception/freeze_exception.rego
# After the freeze only a declared exception changes the release (F.24, GOV-004).
package runs.freeze_exception

import rego.v1

declared(path) if {
	some exception in input.freeze_exception.exceptions
	exception.path == path
}

live(path) if {
	some exception in input.freeze_exception.exceptions
	exception.path == path
	exception.expires >= input.freeze_exception.today
}

# METADATA
# title: A change merged after the freeze is declared in contracts/freeze-exceptions.toml
# custom:
#   code: ERR_FREEZE_CHANGE_UNDECLARED
deny contains denial if {
	some path in input.freeze_exception.changed
	not declared(path)
	said := $"{path} changed after the freeze and no exception declares it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A freeze exception is honoured only until it expires
# custom:
#   code: ERR_FREEZE_EXCEPTION_EXPIRED
deny contains denial if {
	some path in input.freeze_exception.changed
	declared(path)
	not live(path)
	said := $"{path} is declared only by an exception that has expired"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The released artifact is the one built at the freeze
# custom:
#   code: ERR_FREEZE_ARTIFACT_REBUILT
deny contains denial if {
	input.freeze_exception.release_digest != input.freeze_exception.frozen_digest
	release := input.freeze_exception.release_digest
	frozen := input.freeze_exception.frozen_digest
	said := $"{release} is not the artifact built at the freeze, {frozen}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
