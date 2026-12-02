# policies/runs/definition_of_done/definition_of_done.rego
# Done means owned and evidenced (F.20, GOV-003).
package runs.definition_of_done

import rego.v1

# METADATA
# title: A done step's owner and backup are declared roles
# custom:
#   code: ERR_DONE_ROLE_UNDECLARED
deny contains denial if {
	some step in input.definition_of_done.steps
	step.done
	some role in [step.owner, step.backup]
	not role in input.definition_of_done.roles
	said := sprintf("%s names %s, which contracts/roles.toml does not declare", [step.id, role])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A done step's backup is a second role
# custom:
#   code: ERR_DONE_BACKUP_IS_OWNER
deny contains denial if {
	some step in input.definition_of_done.steps
	step.done
	step.backup == step.owner
	said := sprintf("%s names %s as its own backup", [step.id, step.owner])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every done_when entry of a done step has evidence on the ref
# custom:
#   code: ERR_DONE_EVIDENCE_MISSING
deny contains denial if {
	some step in input.definition_of_done.steps
	step.done
	some entry in step.entries
	not entry.evidenced
	said := sprintf("%s is recorded done, but %s has no evidence on the ref", [step.id, entry.entry])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
