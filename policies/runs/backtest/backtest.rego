# policies/runs/backtest/backtest.rego
# F.294: the forecast backtest the score task runs (F.295), bounded and labelled.
package runs.backtest

import rego.v1

# METADATA
# title: The backtest stays inside the Champion's test window
# custom:
#   code: ERR_BACKTEST_WINDOW
deny contains denial if {
	m := input.backtest
	m.window != "CHAMPION_TEST_WINDOW"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the backtest stays inside the Champion's test window",
	}
}

# METADATA
# title: A backtest declares at most 20 origins
# custom:
#   code: ERR_BACKTEST_ORIGINS
deny contains denial if {
	m := input.backtest
	m.origins > 20
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a backtest declares at most 20 origins",
	}
}

# METADATA
# title: Backtest origins are taken backward from the test end
# custom:
#   code: ERR_BACKTEST_ORDER
deny contains denial if {
	m := input.backtest
	m.order != "BACKWARD_FROM_TEST_END"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "backtest origins are taken backward from the test end",
	}
}

# METADATA
# title: The Champion alone scores the backtest
# custom:
#   code: ERR_BACKTEST_MODEL
deny contains denial if {
	m := input.backtest
	m.model != "CHAMPION"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the Champion alone scores the backtest",
	}
}

# METADATA
# title: A backtest reads features as of each origin's cutoff block
# custom:
#   code: ERR_BACKTEST_FEATURES
deny contains denial if {
	m := input.backtest
	m.features != "AS_OF_CUTOFF_BLOCK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a backtest reads features as of each origin's cutoff block",
	}
}

# METADATA
# title: A backtest forecast is labelled apart from live forecasts
# custom:
#   code: ERR_BACKTEST_LABEL
deny contains denial if {
	m := input.backtest
	m.batch_prefix != "backtest-"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a backtest forecast is labelled apart from live forecasts",
	}
}

# METADATA
# title: A backtest writes each key once, insert-only
# custom:
#   code: ERR_BACKTEST_WRITE
deny contains denial if {
	m := input.backtest
	m.write != "INSERT_ONLY_ONCE_PER_KEY"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a backtest writes each key once, insert-only",
	}
}

# METADATA
# title: A backtest never overwrites a live forecast
# custom:
#   code: ERR_BACKTEST_LIVE
deny contains denial if {
	m := input.backtest
	m.live_forecasts != "NEVER_OVERWRITTEN"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a backtest never overwrites a live forecast",
	}
}
