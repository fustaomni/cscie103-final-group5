# policies/runs/architecture_diagram/architecture_diagram.rego
# The diagram shows the system as built, checked against lineage (F.43).
package runs.architecture_diagram

import rego.v1

# METADATA
# title: The diagram runs from sources to dashboard through every layer
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_FLOW
deny contains denial if {
	m := input.architecture_diagram
	m.flow != ["sources", "volume", "bronze", "silver", "gold", "feature_table", "model", "predictions", "dashboard"]
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the diagram runs from sources to dashboard through every layer",
	}
}

# METADATA
# title: The diagram is drawn from the built system
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_SOURCE
deny contains denial if {
	m := input.architecture_diagram
	m.drawn_from != "BUILT_SYSTEM"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the diagram is drawn from the built system",
	}
}

# METADATA
# title: The Job DAG is shown with its failure path
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_DAG
deny contains denial if {
	m := input.architecture_diagram
	m.job_dag != "SHOWN_WITH_FAILURE_PATH"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the Job DAG is shown with its failure path",
	}
}

# METADATA
# title: The ERD inset is the gold star with PK and FK
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_ERD
deny contains denial if {
	m := input.architecture_diagram
	m.erd != "GOLD_STAR_ONE_FACT_THREE_DIMS_PK_FK"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the ERD inset is the gold star: one fact, three dims, PK and FK",
	}
}

# METADATA
# title: Annotations are measured numbers, projections labelled
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_NUMBERS
deny contains denial if {
	m := input.architecture_diagram
	m.numbers != "MEASURED_PROJECTIONS_LABELLED"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "annotations are measured numbers, projections labelled",
	}
}

# METADATA
# title: The diagram is checked against Unity Catalog lineage
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_LINEAGE
deny contains denial if {
	m := input.architecture_diagram
	m.lineage_check != "UNITY_CATALOG_LINEAGE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the diagram is checked against Unity Catalog lineage",
	}
}

# METADATA
# title: A teammate outside data engineering explains the flow from the slide alone
# custom:
#   code: ERR_ARCHITECTURE_DIAGRAM_READER
deny contains denial if {
	m := input.architecture_diagram
	m.reader_test != "OUTSIDE_TEAMMATE_EXPLAINS_FROM_SLIDE"
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "a teammate outside data engineering explains the flow from the slide alone",
	}
}
