# policies/runs/bootstrap_toolchain/bootstrap_toolchain.rego

# METADATA
# title: bootstrap_toolchain
# description: The prelude's answer about the pinned toolchain, judged by rule.
package runs.bootstrap_toolchain

import rego.v1

# METADATA
# title: The toolchain run is supplied, never assumed
# custom:
#   code: ERR_BOOTSTRAP_TOOLCHAIN_INPUT_MISSING
deny contains denial if {
	not input.toolchain
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no toolchain input: an absent run would read as a toolchain in place",
	}
}

# METADATA
# title: A prelude that did not answer installed nothing that can be trusted
# custom:
#   code: ERR_BOOTSTRAP_TOOLCHAIN_UNANSWERED
deny contains denial if {
	input.toolchain.answered == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the prelude's answer did not parse: {input.toolchain.detail}",
	}
}

# METADATA
# title: A platform with no declared artifact is named, never guessed
# custom:
#   code: ERR_BOOTSTRAP_UNSUPPORTED_PLATFORM
deny contains denial if {
	input.toolchain.problem == "unsupported_platform"
	denial := {"code": rego.metadata.rule().custom.code, "message": input.toolchain.message}
}

# METADATA
# title: A toolchain declaration that cannot be read installs nothing
# custom:
#   code: ERR_BOOTSTRAP_DECLARATION_UNREADABLE
deny contains denial if {
	input.toolchain.problem == "declaration_unreadable"
	denial := {"code": rego.metadata.rule().custom.code, "message": input.toolchain.message}
}

# METADATA
# title: An artifact that could not be fetched installs nothing
# custom:
#   code: ERR_BOOTSTRAP_DOWNLOAD_FAILED
deny contains denial if {
	input.toolchain.problem == "download_failed"
	denial := {"code": rego.metadata.rule().custom.code, "message": input.toolchain.message}
}

# METADATA
# title: An artifact whose digest differs from its pin installs nothing
# custom:
#   code: ERR_BOOTSTRAP_DIGEST_MISMATCH
deny contains denial if {
	input.toolchain.problem == "digest_mismatch"
	denial := {"code": rego.metadata.rule().custom.code, "message": input.toolchain.message}
}
