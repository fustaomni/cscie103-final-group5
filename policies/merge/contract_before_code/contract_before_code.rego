# policies/merge/contract_before_code/contract_before_code.rego
# Code lands only under a contract approved before its pull request began (D.612).
package merge.contract_before_code

import rego.v1

# METADATA
# title: The governing contract is approved
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_DRAFT
deny contains denial if {
	some step in input.contract_before_code.steps
	step.state == "draft"
	said := sprintf("%s changes enforced behaviour under %s, which is still a draft", [step.step, step.contract])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The governing contract was approved before the merge-base
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_LATE
deny contains denial if {
	base := input.contract_before_code.base
	some step in input.contract_before_code.steps
	step.approved_in_range
	said := sprintf("%s is governed by %s, approved after its merge-base %s", [step.step, step.contract, base])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: An approval is a merged pull request whose required checks passed
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_APPROVAL_UNPROVEN
deny contains denial if {
	some step in input.contract_before_code.steps
	step.state == "approved"
	not _proven(step)
	said := sprintf("%s: %s has no merged approval whose checks passed", [step.step, step.contract])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: An approval counts only for the head that passed
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_APPROVAL_STALE
deny contains denial if {
	some step in input.contract_before_code.steps
	head := step.approval.head
	passed := step.approval.passed_head
	head != passed
	said := sprintf("%s: %s approved at %s, checks passed at %s", [step.step, step.contract, head, passed])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: The gate judges with the base branch policy
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_POLICY_NOT_BASE
deny contains denial if {
	ref := input.contract_before_code.policy_ref
	base := input.contract_before_code.base
	ref != base
	said := $"judged with the policy at {ref}, not the base branch policy at {base}"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A step touching code names the contracts that govern it
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_UNNAMED
deny contains denial if {
	some step in input.contract_before_code.steps
	step.touches_code
	not step.contracts_named
	said := sprintf("%s touches src or resources and names no governing contract", [step.step])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: A step touching code waits for its contracts' pre-merge steps
# custom:
#   code: ERR_CONTRACT_BEFORE_CODE_PRE_MERGE_OPEN
deny contains denial if {
	some step in input.contract_before_code.steps
	step.touches_code
	step.pre_merge_open != []
	open := concat(", ", step.pre_merge_open)
	said := sprintf("%s touches src or resources before its pre-merge steps %s are done", [step.step, open])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

_proven(step) if {
	step.approval.merged
	step.approval.checks_passed
}
