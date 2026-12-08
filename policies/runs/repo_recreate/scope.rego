# policies/runs/repo_recreate/scope.rego
# A recreation runs only with a token that may delete the repository (D.673).
package runs.repo_recreate

import rego.v1

# METADATA
# title: The gh token holds the delete_repo scope
# custom:
#   code: ERR_REPO_RECREATE_SCOPE_MISSING
deny contains denial if {
	input.repo_recreate.execute
	not "delete_repo" in input.repo_recreate.scopes
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the gh token lacks the delete_repo scope a recreation needs to delete the repository",
	}
}
