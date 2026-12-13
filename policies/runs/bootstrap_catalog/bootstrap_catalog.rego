# METADATA
# title: bootstrap_catalog
# description: The catalog is created only under a plain identifier, on a warehouse (D.357).
package runs.bootstrap_catalog

import rego.v1

# METADATA
# title: The catalog plan is supplied, never assumed
# custom:
#   code: ERR_BOOTSTRAP_CATALOG_INPUT_MISSING
deny contains denial if {
	not input.bootstrap_catalog
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no bootstrap_catalog input: an absent plan would read as nothing to refuse",
	}
}

# METADATA
# title: The catalog name is a plain identifier
# custom:
#   code: ERR_BOOTSTRAP_CATALOG_NAME_UNSAFE
deny contains denial if {
	not input.bootstrap_catalog.identifier_ok
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the catalog name is not a plain lowercase identifier, and would reach SQL unquoted",
	}
}

# METADATA
# title: An absent catalog has a warehouse to be created on
# custom:
#   code: ERR_BOOTSTRAP_CATALOG_NO_WAREHOUSE
deny contains denial if {
	not input.bootstrap_catalog.exists
	input.bootstrap_catalog.warehouse == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no SQL warehouse exists to create the catalog on; Free Edition provisions one",
	}
}

# METADATA
# title: A catalog a suffixed spec names carries the suffix
# custom:
#   code: ERR_BOOTSTRAP_CATALOG_SUFFIX_MISSING
deny contains denial if {
	plan := input.bootstrap_catalog
	plan.required_suffix != null
	not endswith(plan.catalog, plan.required_suffix)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("catalog %s does not end in %s, so it could be one a hand-built pipeline uses", [
			plan.catalog,
			plan.required_suffix,
		]),
	}
}
