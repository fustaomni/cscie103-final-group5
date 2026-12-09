# policies/runs/run_holder/run_holder.rego
# F.186: a writer lock is never read as stale while its pid lives, nor as free while held.
package runs.run_holder

import rego.v1

# METADATA
# title: stale while alive
# description: a lock is called stale only when kill(pid, 0) proved its pid gone.
# custom:
#   code: ERR_RUN_HOLDER_STALE_ALIVE
deny contains denial if {
	input.run_holder.reads_as == "stale"
	input.run_holder.pid_alive != false
	said := sprintf("%s read as stale, but its pid is not proven gone", [input.run_holder.lock])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}

# METADATA
# title: free while held
# description: a lock a run holds is never reported free.
# custom:
#   code: ERR_RUN_HOLDER_FREE_HELD
deny contains denial if {
	input.run_holder.reads_as == "free"
	input.run_holder.held == true
	said := sprintf("%s read as free while a run holds it", [input.run_holder.lock])
	denial := {"code": rego.metadata.rule().custom.code, "message": said}
}
