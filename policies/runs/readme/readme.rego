# policies/runs/readme/readme.rego
# README.md is rendered from the contracts, never written by hand (A.11).
package runs.readme

import rego.v1

# METADATA
# title: README.md is exactly its render from the contracts
# custom:
#   code: ERR_README_DRIFT
deny contains denial if {
	input.readme.committed != input.readme.rendered
	said := "README.md differs from its render: run mise run run readme:render"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
