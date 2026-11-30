# policies/runs/dr_reconstruction/dr_reconstruction.rego
# A disaster recovery reconstruction is named by its checks (F.37, OPS-006).
package runs.dr_reconstruction

import rego.v1

failed contains name if {
	some name, passed in input.dr_reconstruction.checks
	passed == false
}

# METADATA
# title: A reconstruction is named EXACT or FUNCTIONAL
# custom:
#   code: ERR_DR_RECONSTRUCTION_NAMING
deny contains denial if {
	r := input.dr_reconstruction
	not r.claimed in {"EXACT", "FUNCTIONAL"}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the reconstruction is called {r.claimed}, not EXACT or FUNCTIONAL",
	}
}

# METADATA
# title: An EXACT reconstruction passed every check
# custom:
#   code: ERR_DR_RECONSTRUCTION_OVERCLAIMED
deny contains denial if {
	r := input.dr_reconstruction
	r.claimed == "EXACT"
	some name in failed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the reconstruction claims EXACT but its {name} check failed",
	}
}

# METADATA
# title: A reconstruction passing every check is called EXACT
# custom:
#   code: ERR_DR_RECONSTRUCTION_UNDERCLAIMED
deny contains denial if {
	r := input.dr_reconstruction
	r.claimed == "FUNCTIONAL"
	count(failed) == 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the reconstruction claims FUNCTIONAL but its checks give EXACT",
	}
}

# METADATA
# title: A reconstruction is rebuilt outside the production namespace
# custom:
#   code: ERR_DR_RECONSTRUCTION_NAMESPACE
deny contains denial if {
	r := input.dr_reconstruction
	r.rebuilt_into == r.production
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the reconstruction was rebuilt into {r.rebuilt_into}, the production namespace",
	}
}
