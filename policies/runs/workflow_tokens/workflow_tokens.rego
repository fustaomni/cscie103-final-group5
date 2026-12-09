# policies/runs/workflow_tokens/workflow_tokens.rego
# F.187: no workflow step opens or updates a pull request with GITHUB_TOKEN.
package runs.workflow_tokens

import rego.v1

_template := "%s job %s step %d opens or updates a pull request with GITHUB_TOKEN"

# METADATA
# title: pull request written with GITHUB_TOKEN
# description: GitHub starts no pull_request workflow for it, so its checks never count.
# custom:
#   code: ERR_WORKFLOW_TOKENS_GITHUB_TOKEN
deny contains denial if {
	some step in input.workflow_tokens.pr_steps
	step.uses_github_token == true
	said := sprintf(_template, [step.workflow, step.job, step.step])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
