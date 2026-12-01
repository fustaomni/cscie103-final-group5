# policies/runs/rubric_acceptance/rubric_acceptance.rego
# Every rubric line is judged in a declared state (F.23, GOV-005).
package runs.rubric_acceptance

import rego.v1

declared := input.rubric_acceptance.declared

kinds[kind.kind] := kind if {
	some kind in declared.evidence
}

accepted(line) if {
	every state in declared.states {
		state in line.states
	}
}

# METADATA
# title: A rubric line holds only declared states
# custom:
#   code: ERR_RUBRIC_STATE_UNDECLARED
deny contains denial if {
	some line in input.rubric_acceptance.lines
	some state in line.states
	not state in declared.states
	said := sprintf("%s holds %s, which contracts/rubric-states.toml does not declare", [line.line, state])
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: A rubric line names a declared evidence kind
# custom:
#   code: ERR_RUBRIC_KIND_UNDECLARED
deny contains denial if {
	some line in input.rubric_acceptance.lines
	not kinds[line.kind]
	said := sprintf("%s names evidence kind %s, which is not declared", [line.line, line.kind])
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: An accepted line carries every field its evidence kind requires
# custom:
#   code: ERR_RUBRIC_EVIDENCE_MISSING
deny contains denial if {
	some line in input.rubric_acceptance.lines
	accepted(line)
	some field in kinds[line.kind].requires
	not field in line.fields
	said := sprintf("%s holds every state, but its %s evidence lacks %s", [line.line, line.kind, field])
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}

# METADATA
# title: No rubric line carries a field its evidence kind forbids
# custom:
#   code: ERR_RUBRIC_EVIDENCE_FORBIDDEN
deny contains denial if {
	some line in input.rubric_acceptance.lines
	some field in line.fields
	field in kinds[line.kind].forbids
	said := sprintf("%s carries %s, which %s evidence never carries", [line.line, field, line.kind])
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": said,
	}
}
