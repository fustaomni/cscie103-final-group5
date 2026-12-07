# policies/runs/genie_benchmarks/genie_benchmarks.rego
# Ask Genie reads report_published only and is graded on SQL answers (D.13).
package runs.genie_benchmarks

import rego.v1

# METADATA
# title: The companion Genie reads only report_published
# custom:
#   code: ERR_GENIE_BENCHMARKS_READS
deny contains denial if {
	v := input.genie_benchmarks
	v.reads != "REPORT_PUBLISHED_ONLY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the companion Genie reads only report_published",
	}
}

# METADATA
# title: Every benchmark is graded against its SQL answer
# custom:
#   code: ERR_GENIE_BENCHMARKS_GRADING
deny contains denial if {
	v := input.genie_benchmarks
	v.grading != "SQL_ANSWER_RESULT_MATCH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every benchmark is graded against its SQL answer",
	}
}

# METADATA
# title: Every benchmark question is answered correctly
# custom:
#   code: ERR_GENIE_BENCHMARKS_THRESHOLD
deny contains denial if {
	v := input.genie_benchmarks
	v.accuracy_threshold < 1
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "every benchmark question is answered correctly",
	}
}

# METADATA
# title: Three benchmark questions are declared
# custom:
#   code: ERR_GENIE_BENCHMARKS_COUNT
deny contains denial if {
	v := input.genie_benchmarks
	count(v.benchmarks) < 3
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "three benchmark questions are declared",
	}
}
