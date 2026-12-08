# policies/runs/repo_recreate/repo_recreate.rego

# METADATA
# title: Repository recreation policy
# description: A hosted repository is recreated only from a clean history that needs it (D.636).
package runs.repo_recreate

import rego.v1

recreation := input.repo_recreate

# METADATA
# title: The recreation must be observed
# custom:
#   code: ERR_REPO_RECREATE_INPUT_MISSING
deny contains denial if {
	not recreation.contract
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the recreation was not observed",
	}
}

# METADATA
# title: No branch or tag holds a refused line
# custom:
#   code: ERR_REPO_RECREATE_HISTORY_UNCLEAN
deny contains denial if {
	some sha in recreation.affected
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{sha} still holds a refused line on a branch or tag; scrub it first",
	}
}

# METADATA
# title: Some commit only a hidden ref holds needs clearing
# custom:
#   code: ERR_REPO_RECREATE_UNNEEDED
deny contains denial if {
	recreation.contract
	count(recreation.affected) == 0
	count(recreation.residue) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no commit only a hidden ref holds: a recreation would clear nothing",
	}
}

# METADATA
# title: The mirror holds a branch or tag to push
# custom:
#   code: ERR_REPO_RECREATE_NOTHING_TO_PUSH
deny contains denial if {
	recreation.contract
	count(recreation.refs) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the mirror holds no branch or tag to push",
	}
}

# METADATA
# title: No one is invited while invitations are held
# custom:
#   code: ERR_REPO_RECREATE_INVITE_HELD
deny contains denial if {
	recreation.invitations == "held"
	some invite in recreation.invites
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{invite.login} would be invited while invitations are held",
	}
}
