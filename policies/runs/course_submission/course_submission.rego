# policies/runs/course_submission/course_submission.rego
# Twenty slides, fifteen plus five minutes, all six present, submitted and checked (F.45).
package runs.course_submission

import rego.v1

# METADATA
# title: The deck is at most 20 slides, title plus 19
# custom:
#   code: ERR_COURSE_SUBMISSION_SLIDES
deny contains denial if {
	m := input.course_submission
	m.slides_max != 20
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the deck is at most 20 slides, title plus 19",
	}
}

# METADATA
# title: The presentation takes 15 minutes
# custom:
#   code: ERR_COURSE_SUBMISSION_PRESENT
deny contains denial if {
	m := input.course_submission
	m.present_minutes != 15
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the presentation takes 15 minutes",
	}
}

# METADATA
# title: Q&A takes 5 minutes
# custom:
#   code: ERR_COURSE_SUBMISSION_QA
deny contains denial if {
	m := input.course_submission
	m.qa_minutes != 5
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "Q&A takes 5 minutes",
	}
}

# METADATA
# title: All six members present live
# custom:
#   code: ERR_COURSE_SUBMISSION_PRESENTERS
deny contains denial if {
	m := input.course_submission
	m.presenters != "ALL_SIX_LIVE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "all six members present live",
	}
}

# METADATA
# title: An absent member's recorded segment is played in their place
# custom:
#   code: ERR_COURSE_SUBMISSION_ABSENT
deny contains denial if {
	m := input.course_submission
	m.absent_member != "RECORDED_SEGMENT_PLAYED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "an absent member's recorded segment is played in their place",
	}
}

# METADATA
# title: The Canvas submission completes before its deadline
# custom:
#   code: ERR_COURSE_SUBMISSION_CANVAS
deny contains denial if {
	m := input.course_submission
	m.submission != "CANVAS_BEFORE_DEADLINE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the Canvas submission completes before its deadline",
	}
}

# METADATA
# title: A non-author opens each export outside the workspace
# custom:
#   code: ERR_COURSE_SUBMISSION_EXPORT
deny contains denial if {
	m := input.course_submission
	m.export_check != "NON_AUTHOR_OPENS_OUTSIDE_WORKSPACE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a non-author opens each export outside the workspace",
	}
}

# METADATA
# title: Each member emails their own ratings
# custom:
#   code: ERR_COURSE_SUBMISSION_RATINGS
deny contains denial if {
	m := input.course_submission
	m.ratings != "EACH_MEMBER_EMAILS_OWN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each member emails their own ratings",
	}
}

# METADATA
# title: The group information form is filed from the meeting log
# custom:
#   code: ERR_COURSE_SUBMISSION_FORM
deny contains denial if {
	m := input.course_submission
	m.group_form != "FILED_FROM_MEETING_LOG"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the group information form is filed from the meeting log",
	}
}
