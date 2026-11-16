# METADATA
# title: source_port
# description: A port is planned only for the paths it names.
package runs.source_port

import rego.v1

# METADATA
# title: The port request is supplied, never assumed
# custom:
#   code: ERR_PORT_INPUT_MISSING
deny contains denial if {
	not input.source_port
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no source_port input: an absent request would read as nothing to refuse",
	}
}

# METADATA
# title: A port names at least one path
# custom:
#   code: ERR_PORT_NO_PATHS
deny contains denial if {
	input.source_port
	count(input.source_port.paths) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a port names no path, so nothing would be planned",
	}
}
