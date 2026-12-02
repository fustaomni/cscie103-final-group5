# policies/runs/candidate_listing/candidate_listing.rego
# The candidate listing is frozen once per run (B.19, ING-006).
package runs.candidate_listing

import rego.v1

required_candidates := ["ADMITTED", "REJECTED", "ALIAS"]

missing_candidates contains part if {
	l := input.candidate_listing
	some part in required_candidates
	not part in l.candidates
}

# METADATA
# title: admit_files lists landing/incoming once per run
# custom:
#   code: ERR_CANDIDATE_LISTING_LISTINGS
deny contains denial if {
	l := input.candidate_listing
	l.listings_per_run != 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "admit_files lists landing/incoming once per run",
	}
}

# METADATA
# title: The listing is taken at the start of the run
# custom:
#   code: ERR_CANDIDATE_LISTING_TIME
deny contains denial if {
	l := input.candidate_listing
	l.listing_time != "RUN_START"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the listing is taken at the start of the run",
	}
}

# METADATA
# title: Selected candidates equal admitted plus rejected plus aliases
# custom:
#   code: ERR_CANDIDATE_LISTING_CANDIDATES
deny contains denial if {
	count(missing_candidates) > 0
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "selected candidates equal admitted plus rejected plus aliases",
	}
}

# METADATA
# title: A pending-recovery payload is reconciled separately
# custom:
#   code: ERR_CANDIDATE_LISTING_PENDING
deny contains denial if {
	l := input.candidate_listing
	l.pending_recovery != "RECONCILED_SEPARATELY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a pending-recovery payload is reconciled separately, never counted as a candidate",
	}
}

# METADATA
# title: A late file is logged post-cutoff and selected by the next run
# custom:
#   code: ERR_CANDIDATE_LISTING_LATE
deny contains denial if {
	l := input.candidate_listing
	l.late_arrivals != "POST_CUTOFF_NEXT_RUN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a file landing after the listing is logged post-cutoff and selected by the next run",
	}
}

# METADATA
# title: Each decision stays bound to its contract revision
# custom:
#   code: ERR_CANDIDATE_LISTING_BINDING
deny contains denial if {
	l := input.candidate_listing
	l.decision_binding != "CONTRACT_REVISION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each decision stays bound to its contract revision",
	}
}

# METADATA
# title: A migration adds a revalidation row and never edits a decision
# custom:
#   code: ERR_CANDIDATE_LISTING_MIGRATION
deny contains denial if {
	l := input.candidate_listing
	l.migration != "REVALIDATION_ROW"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a migration adds a revalidation row and never edits a decision",
	}
}

# METADATA
# title: An incomplete admission is never published
# custom:
#   code: ERR_CANDIDATE_LISTING_INCOMPLETE
deny contains denial if {
	l := input.candidate_listing
	l.publish_when_incomplete
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an incomplete admission is never published",
	}
}
