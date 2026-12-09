# policies/runs/commit_message/commit_message.rego

# METADATA
# title: commit_message
# description: A commit message carries only the trailers the repository declares.
package runs.commit_message

import rego.v1

declared_keys contains lower(key) if {
	some key in input.commit_messages.declared.keys
}

# METADATA
# title: The commit messages are observed, never assumed
# custom:
#   code: ERR_COMMIT_MESSAGE_UNOBSERVED
deny contains denial if {
	not input.commit_messages
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no commit messages were observed: an absent observation would read as clean",
	}
}

# METADATA
# title: Every trailer key is declared
# custom:
#   code: ERR_TRAILER_UNDECLARED
deny contains denial if {
	some commit in input.commit_messages.commits
	not commit.merged
	some trailer in commit.trailers
	not lower(trailer.key) in declared_keys
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{commit.sha} carries an undeclared {trailer.key} trailer",
	}
}

# METADATA
# title: No trailer carries a link
# custom:
#   code: ERR_TRAILER_LINK
deny contains denial if {
	some commit in input.commit_messages.commits
	not commit.merged
	some trailer in commit.trailers
	contains(trailer.value, "://")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{commit.sha} carries a link in its {trailer.key} trailer",
	}
}

# METADATA
# title: History a merge brings in carries no refused trailer
# custom:
#   code: ERR_TRAILER_REINTRODUCED
deny contains denial if {
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "re-clone the repository",
	}
	some commit in input.commit_messages.commits
	commit.merged
	some trailer in commit.trailers
	refused(trailer)
}

refused(trailer) if not lower(trailer.key) in declared_keys

refused(trailer) if contains(trailer.value, "://")
