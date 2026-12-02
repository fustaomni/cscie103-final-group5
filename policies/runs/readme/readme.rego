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

# METADATA
# title: README.md is the only Markdown, and only its render
# custom:
#   code: ERR_README_HAND_WRITTEN_MARKDOWN
deny contains denial if {
	some path in input.readme.hand_written
	said := $"{path} is hand-written Markdown: README.md is the only Markdown, rendered"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
