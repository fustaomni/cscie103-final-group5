# policies/runs/deploy_rollback/deploy_rollback.rego

# METADATA
# title: deploy_rollback
# description: Prod is rolled back only to a gated release tag main contains, through deploy.yml.
package runs.deploy_rollback

import rego.v1

_request := input.deploy_rollback

_unobserved contains field if {
	some field in ["commit", "contained", "triggers", "gate"]
	_request[field] == null
}

# METADATA
# title: The rollback request is supplied, never assumed
# custom:
#   code: ERR_DEPLOY_ROLLBACK_INPUT_MISSING
deny contains denial if {
	not input.deploy_rollback
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no deploy_rollback input: an absent observation would read as cleared to roll back",
	}
}

# METADATA
# title: Every state a rollback depends on was read
# custom:
#   code: ERR_DEPLOY_ROLLBACK_UNOBSERVED
deny contains denial if {
	count(_unobserved) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_unobserved} could not be read: a rollback is never decided unread",
	}
}

# METADATA
# title: A rollback redeploys a release tag
# custom:
#   code: ERR_DEPLOY_ROLLBACK_NOT_RELEASE_TAG
deny contains denial if {
	not regex.match(`^v[0-9]+$`, _request.release)
	tag := _request.release
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{tag} is not a release tag (v<number>): only a release is redeployed",
	}
}

# METADATA
# title: The release tag's commit is on main
# custom:
#   code: ERR_DEPLOY_ROLLBACK_NOT_ON_MAIN
deny contains denial if {
	_request.contained == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_request.release} resolves to {_request.commit}, which main does not contain",
	}
}

# METADATA
# title: The rollback workflow declares a workflow_dispatch trigger
# custom:
#   code: ERR_DEPLOY_ROLLBACK_NOT_DISPATCHABLE
deny contains denial if {
	_request.triggers != null
	not "workflow_dispatch" in _request.triggers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_request.workflow} has no workflow_dispatch trigger: GitHub would refuse it",
	}
}

# METADATA
# title: The quality gate passed on the release being redeployed
# custom:
#   code: ERR_DEPLOY_ROLLBACK_GATE_NOT_PASSED
deny contains denial if {
	_request.gate != null
	_request.gate != "success"
	release := _request.release
	gate := _request.gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the quality gate on {release} is {gate}, not success: nothing is redeployed",
	}
}
