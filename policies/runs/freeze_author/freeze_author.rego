# policies/runs/freeze_author/freeze_author.rego
# While the code freeze holds, only the releaser or the README refresh's bot merges (F.182).
package runs.freeze_author

import rego.v1

allowed(author) if author == input.freeze_author.releaser

allowed(author) if author in input.freeze_author.bots

# METADATA
# title: The freeze-author check is supplied, never assumed
# custom:
#   code: ERR_FREEZE_AUTHOR_INPUT_MISSING
deny contains denial if {
	not input.freeze_author
	said := "no freeze-author/v1 input was supplied"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: While the freeze holds, the releaser's login is set before any change is judged
# custom:
#   code: ERR_FREEZE_RELEASER_UNSET
deny contains denial if {
	input.freeze_author.holds
	input.freeze_author.author != ""
	input.freeze_author.releaser == ""
	said := "the freeze holds and RELEASER_LOGIN is unset, so no author can be admitted"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: While the freeze holds, only the releaser or the README refresh's bot authors a change
# custom:
#   code: ERR_FREEZE_AUTHOR_UNDECLARED
deny contains denial if {
	input.freeze_author.holds
	input.freeze_author.releaser != ""
	author := input.freeze_author.author
	author != ""
	not allowed(author)
	said := $"{author} is neither the releaser nor the README refresh's bot while the freeze holds"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: While the freeze holds, every declared collaborator holds pull
# custom:
#   code: ERR_FREEZE_COLLABORATOR_WRITES
deny contains denial if {
	input.freeze_author.holds
	some collaborator in input.freeze_author.collaborators
	collaborator.permission != "pull"
	said := $"{collaborator.github} is declared at {collaborator.permission} while the freeze holds"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
