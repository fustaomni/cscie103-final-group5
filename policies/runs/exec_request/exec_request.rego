# policies/runs/exec_request/exec_request.rego

# METADATA
# title: Exec request policy
# description: A subprocess is asked for by absolute path, so PATH never chooses what runs (D.146).
package runs.exec_request

import rego.v1

request := input.exec_request

# METADATA
# title: The exec request must be observed
# custom:
#   code: ERR_EXEC_REQUEST_INPUT_MISSING
deny contains denial if {
	not request.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the exec request was not observed",
	}
}

# METADATA
# title: A program is given as an absolute path
# custom:
#   code: ERR_EXEC_PROGRAM_UNPINNED
deny contains denial if {
	request.contract
	not startswith(request.program, "/")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{request.program}: a program runs by its absolute path, never looked up on PATH",
	}
}
