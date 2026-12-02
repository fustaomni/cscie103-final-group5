# policies/runs/identity_smoke/identity_smoke.rego
# Every identity that deploys or reads is proven before the pipeline runs (D.16, INT-007).
package runs.identity_smoke

import rego.v1

granted(principal, target, action) if {
	some role in input.identity_smoke.roles
	role.principal == principal
	some permit in role.permits
	permit.object == target
	action in permit.actions
}

# METADATA
# title: Every identity declares the probe that proves it
# custom:
#   code: ERR_IDENTITY_UNPROBED
deny contains denial if {
	some identity in input.identity_smoke.identities
	count(identity.probes) == 0
	said := sprintf("%s (%s) declares no probe", [identity.identity, identity.principal])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A probe expects only access the authorization matrix grants
# custom:
#   code: ERR_PROBE_UNGRANTED
deny contains denial if {
	some identity in input.identity_smoke.identities
	some probe in identity.probes
	not granted(identity.principal, probe.object, probe.action)
	said := sprintf(
		"%s probes %s on %s, which the authorization matrix does not grant",
		[identity.identity, probe.action, probe.object],
	)
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
