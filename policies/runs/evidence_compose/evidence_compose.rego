# policies/runs/evidence_compose/evidence_compose.rego

# METADATA
# title: evidence_compose
# description: An evidence record is composed only from declared checks and recorded runs.
package runs.evidence_compose

import rego.v1

_request := input.evidence_compose

# METADATA
# title: The compose request is supplied, never assumed
# custom:
#   code: ERR_EVIDENCE_COMPOSE_INPUT_MISSING
deny contains denial if {
	not input.evidence_compose
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no evidence_compose input: an absent observation would read as a record to write",
	}
}

# METADATA
# title: The record is declared in contracts/evidence-queries.toml
# custom:
#   code: ERR_EVIDENCE_COMPOSE_UNDECLARED
deny contains denial if {
	_request.declared == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%v is not a record contracts/evidence-queries.toml declares", [_request.record]),
	}
}

# METADATA
# title: Every run the record is composed from was recorded
# custom:
#   code: ERR_EVIDENCE_COMPOSE_UNRECORDED
deny contains denial if {
	count(_request.unrecorded) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("runs %v are not recorded under evidence/runs: run evidence:record first", [_request.unrecorded]),
	}
}

# METADATA
# title: The record is composed from the runs it declares
# custom:
#   code: ERR_EVIDENCE_COMPOSE_RUN_COUNT
deny contains denial if {
	_request.declared == true
	count(_request.run_ids) != _request.runs_needed
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%v needs %v runs, given %v", [_request.record, _request.runs_needed, count(_request.run_ids)]),
	}
}

# METADATA
# title: The deployed commit is a full sha
# custom:
#   code: ERR_EVIDENCE_COMPOSE_COMMIT
deny contains denial if {
	not regex.match(`^[0-9a-f]{40}$`, _request.commit)
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("%v is not a full commit sha", [_request.commit]),
	}
}

# METADATA
# title: The declared checks are the skeleton's components
# custom:
#   code: ERR_EVIDENCE_COMPOSE_CHECKS
deny contains denial if {
	_request.declared == true
	{one | some one in _request.checked} != {one | some one in _request.components}
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": sprintf("checks %v are not the components %v", [_request.checked, _request.components]),
	}
}
