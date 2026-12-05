# policies/runs/security_hold/security_hold.rego
# A held batch regains access only through the recovery states (D.21, SEC-006).
package runs.security_hold

import rego.v1

# METADATA
# title: A failed probe revokes SELECT and records its reason and window
# custom:
#   code: ERR_SECURITY_HOLD_ENTRY
deny contains denial if {
	v := input.security_hold
	v.hold_entry != "REVOKE_AND_RECORD_WINDOW"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failed probe revokes SELECT and records its reason and window",
	}
}

# METADATA
# title: Remediation is a pull request whose seven cases pass on prosumers_ci
# custom:
#   code: ERR_SECURITY_HOLD_REMEDIATION
deny contains denial if {
	v := input.security_hold
	v.remediation != "PR_PASSING_SEVEN_CASES_ON_CI"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "remediation is a pull request whose seven cases pass on prosumers_ci",
	}
}

# METADATA
# title: Re-verification re-grants SELECT to the two probe principals only
# custom:
#   code: ERR_SECURITY_HOLD_REVERIFY
deny contains denial if {
	v := input.security_hold
	v.reverify_grants != "PROBE_PRINCIPALS_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "re-verification re-grants SELECT to the two probe principals only",
	}
}

# METADATA
# title: A failed re-verification revokes again and keeps the schedule paused
# custom:
#   code: ERR_SECURITY_HOLD_FAILED_REVERIFY
deny contains denial if {
	v := input.security_hold
	v.failed_reverify != "REVOKE_AND_KEEP_PAUSED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a failed re-verification revokes again and keeps the schedule paused",
	}
}

# METADATA
# title: Access is restored only by the bundle's grants and both users' rerun
# custom:
#   code: ERR_SECURITY_HOLD_RESTORE
deny contains denial if {
	v := input.security_hold
	v.restore != "BUNDLE_GRANTS_AND_USER_RERUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "access is restored only by the bundle's grants and both users' rerun",
	}
}

# METADATA
# title: A successful replacement job alone never restores access
# custom:
#   code: ERR_SECURITY_HOLD_REPLACEMENT
deny contains denial if {
	v := input.security_hold
	v.replacement_job != "NEVER_RESTORES"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a successful replacement job alone never restores access",
	}
}

# METADATA
# title: Every transition is logged with its reason, operator and evidence
# custom:
#   code: ERR_SECURITY_HOLD_TRANSITIONS
deny contains denial if {
	v := input.security_hold
	v.transitions != "LOGGED_WITH_REASON_OPERATOR_EVIDENCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every transition is logged with its reason, operator and evidence",
	}
}
