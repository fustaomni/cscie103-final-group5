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
