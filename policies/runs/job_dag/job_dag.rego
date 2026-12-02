# policies/runs/job_dag/job_dag.rego
# The job runs the declared DAG (F.26, INT-003).
package runs.job_dag

import rego.v1

edges[listed.task] := listed.upstream if {
	some listed in input.job_dag.declared
}

declared_upstream(name) := {upstream |
	some listed in input.job_dag.declared
	listed.task == name
	some upstream in listed.upstream
}

written_upstream(name, table) if {
	some ancestor in graph.reachable(edges, {name})
	ancestor != name
	some listed in input.job_dag.declared
	listed.task == ancestor
	table in listed.writes
}

# METADATA
# title: Every job task depends exactly as the declared DAG says
# custom:
#   code: ERR_JOB_DAG_DRIFT
deny contains denial if {
	some job_task in input.job_dag.job
	{upstream | some upstream in job_task.depends_on} != declared_upstream(job_task.task)
	said := $"{job_task.task} depends on tasks the declared DAG does not give it"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: Every table a task reads is written by a task upstream of it
# custom:
#   code: ERR_JOB_DAG_UNSOURCED_READ
deny contains denial if {
	some listed in input.job_dag.declared
	some table in listed.reads
	not written_upstream(listed.task, table)
	said := $"{listed.task} reads {table}, which no upstream task writes"
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
