# policies/runs/toolchain/toolchain.rego

# METADATA
# title: toolchain
# description: Every tool a task runs resolves from the flake's devShell.
package runs.toolchain

import rego.v1

provided contains name if {
	some name in input.toolchain.devshell
}

# THE REPAIR PATH (D.600): the tasks that edit the declaration are never refused by the two
# rules that compare it with the devShell, so a package added before its declaration can be
# declared. The store and observation rules still judge them.
repairs := {"source:apply", "source:outline", "source:read", "source:search"}

repair if input.toolchain.task in repairs

declared_pnames contains pname(tool) if {
	some tool in input.toolchain.declared
}

pname(tool) := tool.pname if tool.pname != ""

pname(tool) := tool.attribute if tool.pname == ""

semantic(version) := concat(".", array.slice(array.concat(split(bare, "."), ["0", "0"]), 0, 3)) if {
	bare := regex.replace(version, `[^0-9.].*$`, "")
}

# METADATA
# title: The toolchain is observed, never assumed
# custom:
#   code: ERR_TOOLCHAIN_UNOBSERVED
deny contains denial if {
	not input.toolchain
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no toolchain was observed: an absent observation would read as the flake's",
	}
}

# METADATA
# title: Every tool resolves inside the Nix store
# custom:
#   code: ERR_TOOL_OUTSIDE_STORE
deny contains denial if {
	input.toolchain.shell == "nix"
	some tool in input.toolchain.observed
	not startswith(tool.path, "/nix/store/")
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{tool.name} resolves to '{tool.path}', outside /nix/store",
	}
}

# METADATA
# title: The devShell provides every declared tool
# custom:
#   code: ERR_TOOL_NOT_IN_DEVSHELL
deny contains denial if {
	input.toolchain.shell == "nix"
	not repair
	some tool in input.toolchain.declared
	not pname(tool) in provided
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{tool.name} is declared, but the devShell installs no {pname(tool)}",
	}
}

# METADATA
# title: The declaration names every devShell package
# custom:
#   code: ERR_DEVSHELL_UNDECLARED
deny contains denial if {
	input.toolchain.shell == "nix"
	not repair
	some name in input.toolchain.devshell
	not name in declared_pnames
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the devShell installs {name}, which contracts/toolchain.toml does not declare",
	}
}

# METADATA
# title: Every tool meets its declared minimum
# custom:
#   code: ERR_TOOL_BELOW_MINIMUM
deny contains denial if {
	input.toolchain.shell == "nix"
	some tool in input.toolchain.declared
	tool.minimum != ""
	some seen in input.toolchain.observed
	seen.name == tool.name
	regex.match(`^[0-9]`, seen.version)
	semver.compare(semantic(seen.version), semantic(tool.minimum)) < 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{tool.name} {seen.version} is below its declared minimum {tool.minimum}",
	}
}
