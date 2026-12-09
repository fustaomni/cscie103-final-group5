# scripts/gateway_recorder.py
"""The gateway's recorder: the only role that appends to the run ledger (D.143, D.110).

A refusal and a run are sealed alike, by the signer the gateway resolved before it judged
anything, so the ledger has one writer whatever the other roles do.
"""

from __future__ import annotations

from run_ledger import append

# THE ONE APPEND (D.143): the gateway records through this name, and no other role imports the
# ledger's append, so every run is sealed in exactly one place.
record = append
