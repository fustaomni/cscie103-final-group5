# policies/runs/environment_portability/environment_portability.rego
# Every environment the bundle deploys to is declared (F.22, INT-006).
package runs.environment_portability

import rego.v1

declared(name) if {
	some listed in input.environment_portability.declared
	listed.target == name
}

catalog_keys := {"catalog", "catalog_name"}

# The schema a target deploys: its own schema variable when the bundle resolves one, else the
# bundle-wide default (F.178).
deployed(target) := object.get(
	input.environment_portability.resolved,
	[target, "schema_name"],
	input.environment_portability.schema_name,
)

foreign(_, name) if {
	name in input.environment_portability.foreign_schemas
}

# A listed schema is foreign to a target that runs as anyone but its owner: Unity Catalog makes
# a schema's creator its owner, so a schema this bundle created is owned by its run_as (F.178).
foreign(target, name) if {
	run_as := object.get(input.environment_portability.resolved, [target, "run_as"], "")
	run_as != ""
	some schema in input.environment_portability.listed
	split(schema.full_name, ".")[1] == name
	schema.owner != run_as
}

# METADATA
# title: Every target the bundle deploys to is declared
# custom:
#   code: ERR_ENV_TARGET_UNDECLARED
deny contains denial if {
	some name in input.environment_portability.bundle_targets
	not declared(name)
	said := $"target {name} is deployed to but contracts/environments.toml does not declare it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A resource names its catalog only through the catalog variable
# custom:
#   code: ERR_ENV_CATALOG_UNDECLARED
deny contains denial if {
	some found in input.environment_portability.values
	found.key in catalog_keys
	not startswith(found.value, "${var.catalog}")
	said := $"{found.file} names catalog {found.value} outside the declared catalog variable"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A resource never hardcodes a workspace host
# custom:
#   code: ERR_ENV_HOST_HARDCODED
deny contains denial if {
	some found in input.environment_portability.values
	contains(found.value, "://")
	contains(found.value, "databricks")
	said := $"{found.file} hardcodes the workspace host {found.value}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A resource reaches a workspace or volume path only through a variable
# custom:
#   code: ERR_ENV_PATH_HARDCODED
deny contains denial if {
	some found in input.environment_portability.values
	some prefix in ["/Workspace", "/Volumes"]
	startswith(found.value, prefix)
	not contains(found.value, "${")
	said := $"{found.file} hardcodes the path {found.value}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: No target deploys the bundle's schema into a schema the bundle did not create
# custom:
#   code: ERR_ENV_SCHEMA_FOREIGN
deny contains denial if {
	some target in input.environment_portability.declared
	name := concat("", [target.schema_prefix, deployed(target.target)])
	foreign(target.target, name)
	said := $"target {target.target} deploys schema {name}, which the bundle did not create"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
