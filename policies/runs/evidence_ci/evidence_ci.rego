# policies/runs/evidence_ci/evidence_ci.rego

# METADATA
# title: evidence_ci
# description: Evidence is composed as the CI principal only for a declared record and its runs.
package runs.evidence_ci

import rego.v1

_request := input.evidence_ci

_unobserved contains field if {
	some field in ["head", "triggers", "gate"]
	_request[field] == null
}

# METADATA
# title: The evidence request is supplied, never assumed
# custom:
#   code: ERR_EVIDENCE_CI_INPUT_MISSING
deny contains denial if {
	not input.evidence_ci
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no evidence_ci input: an absent observation would read as cleared to compose",
	}
}

# METADATA
# title: Every state the dispatch depends on was read
# custom:
#   code: ERR_EVIDENCE_CI_UNOBSERVED
deny contains denial if {
	count(_unobserved) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_unobserved} could not be read: evidence is never composed unread",
	}
}

# METADATA
# title: The record is one contracts/evidence-queries.toml declares
# custom:
#   code: ERR_EVIDENCE_CI_RECORD_UNDECLARED
deny contains denial if {
	_request.declared == false
	record := _request.record
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{record} is not a record contracts/evidence-queries.toml declares",
	}
}

# METADATA
# title: The record names the runs it is composed from
# custom:
#   code: ERR_EVIDENCE_CI_NO_RUNS
deny contains denial if {
	count(_request.runs) == 0
	record := _request.record
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"no run ids were named for {record}: a record is composed from its runs",
	}
}

# METADATA
# title: The deploy workflow declares a workflow_dispatch trigger
# custom:
#   code: ERR_EVIDENCE_CI_NOT_DISPATCHABLE
deny contains denial if {
	_request.triggers != null
	not "workflow_dispatch" in _request.triggers
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{_request.workflow} has no workflow_dispatch trigger: GitHub would refuse it",
	}
}

# METADATA
# title: The quality gate passed on the head that composes
# custom:
#   code: ERR_EVIDENCE_CI_GATE_NOT_PASSED
deny contains denial if {
	_request.gate != null
	_request.gate != "success"
	ref := _request.ref
	gate := _request.gate
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the quality gate on {ref} is {gate}, not success: nothing is composed",
	}
}

# METADATA
# title: Composing evidence never redeploys prod
# custom:
#   code: ERR_EVIDENCE_CI_WOULD_DEPLOY
deny contains denial if {
	not _composes_without_deploying
	workflow := _request.workflow
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"composing in {workflow} would run {_request.deploying}: it never redeploys prod",
	}
}

# F.236: read from the workflow, an empty list of prod-changing commands is the only pass.
_composes_without_deploying if {
	is_array(_request.deploying)
	count(_request.deploying) == 0
}
