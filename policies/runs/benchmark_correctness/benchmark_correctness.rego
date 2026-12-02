# policies/runs/benchmark_correctness/benchmark_correctness.rego
# Correct first, then fast; a wrong layout is never ranked (F.36).
package runs.benchmark_correctness

import rego.v1

# METADATA
# title: Four layouts are benchmarked
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_LAYOUTS
deny contains denial if {
	m := input.benchmark_correctness
	m.layouts != 4
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "four layouts are benchmarked",
	}
}

# METADATA
# title: Correctness is gated before any timing
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_ORDER
deny contains denial if {
	m := input.benchmark_correctness
	m.order != "CORRECTNESS_GATE_THEN_TIMING"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "correctness is gated before any timing",
	}
}

# METADATA
# title: Keys, multiplicities, integers and decimals compare exactly
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_EXACT
deny contains denial if {
	m := input.benchmark_correctness
	m.exact_compare != "KEYS_MULTIPLICITIES_INTEGERS_DECIMALS"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "keys, multiplicities, integers and decimals compare exactly",
	}
}

# METADATA
# title: Doubles compare within a declared relative tolerance
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_TOLERANCE
deny contains denial if {
	m := input.benchmark_correctness
	m.double_tolerance != "RELATIVE_1E-9_OF_MAX_ABS_A_ABS_B_1_KWH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "doubles compare within a declared relative tolerance",
	}
}

# METADATA
# title: A layout whose result differs is failed and never ranked
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_FAILED
deny contains denial if {
	m := input.benchmark_correctness
	m.failed_layout != "MARKED_FAILED_NEVER_RANKED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a layout whose result differs is failed and never ranked",
	}
}

# METADATA
# title: One cold and five warm runs, median reported
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_RUNS
deny contains denial if {
	m := input.benchmark_correctness
	m.runs != "ONE_COLD_FIVE_WARM_MEDIAN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "one cold and five warm runs, median reported",
	}
}

# METADATA
# title: The result cache is off
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_CACHE
deny contains denial if {
	m := input.benchmark_correctness
	m.result_cache != "OFF"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the result cache is off",
	}
}

# METADATA
# title: Each layout copy is fingerprint-equal to its source
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_COPIES
deny contains denial if {
	m := input.benchmark_correctness
	m.copies != "FINGERPRINT_EQUAL_TO_SOURCE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "each layout copy is fingerprint-equal to its source",
	}
}

# METADATA
# title: Scale projections are labelled, never claimed
# custom:
#   code: ERR_BENCHMARK_CORRECTNESS_PROJECTIONS
deny contains denial if {
	m := input.benchmark_correctness
	m.projections != "LABELLED_NEVER_CLAIMED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "scale projections are labelled, never claimed",
	}
}
