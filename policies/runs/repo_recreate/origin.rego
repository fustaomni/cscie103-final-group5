# policies/runs/repo_recreate/origin.rego
# A recreation names the repository its checkout's origin points at (D.649).
package runs.repo_recreate

import rego.v1

# METADATA
# title: The checkout names a repository
# custom:
#   code: ERR_REPO_RECREATE_NO_ORIGIN
deny contains denial if {
	input.repo_recreate.origin == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%s has no origin, so it names no repository", [input.repo_recreate.checkout]),
	}
}
