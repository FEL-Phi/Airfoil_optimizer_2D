import math


def load_constraint_specs(
    execution_config: dict,
) -> list[dict]:
    """Lädt und validiert die Hard Constraints."""

    constraint_config = execution_config.get(
        "constraints",
        {},
    )

    if not constraint_config.get("enabled", False):
        return []

    items = constraint_config.get("items", [])

    if not isinstance(items, list):
        raise ValueError(
            "constraints.items muss eine Liste sein."
        )

    specifications = []
    used_names = set()

    for index, item in enumerate(items, start=1):
        name = str(
            item.get("name", "")
        ).strip()

        if not name:
            raise ValueError(
                f"Constraint {index} besitzt keinen Namen."
            )

        if name in used_names:
            raise ValueError(
                f"Constraint-Name mehrfach vorhanden: {name}"
            )

        constraint_type = str(
            item.get("type", "hard")
        ).strip().casefold()

        if constraint_type != "hard":
            raise ValueError(
                f"Unbekannter Constraint-Typ bei "
                f"'{name}': {constraint_type}"
            )

        source = str(
            item.get("source", "postprocessing")
        ).strip().casefold()

        if source not in {
            "postprocessing",
            "parameter",
        }:
            raise ValueError(
                f"Unbekannte Quelle bei '{name}': {source}"
            )

        value_name = str(
            item.get("value_name", "")
        ).strip()

        if not value_name:
            raise ValueError(
                f"Constraint '{name}' enthält "
                "kein value_name."
            )

        operator = str(
            item.get("operator", "")
        ).strip()

        if operator not in {
            "<=",
            ">=",
            "==",
        }:
            raise ValueError(
                f"Unbekannter Operator bei "
                f"'{name}': {operator}"
            )

        limit = float(item["limit"])
        tolerance = float(
            item.get("tolerance", 0.0)
        )
        violation_scale = float(
            item.get("violation_scale", 1.0)
        )

        if not math.isfinite(limit):
            raise ValueError(
                f"Ungültiges Limit bei '{name}'."
            )

        if tolerance < 0.0:
            raise ValueError(
                f"Die Toleranz bei '{name}' "
                "darf nicht negativ sein."
            )

        if (
            not math.isfinite(violation_scale)
            or violation_scale <= 0.0
        ):
            raise ValueError(
                f"violation_scale bei '{name}' "
                "muss größer als 0 sein."
            )

        specifications.append(
            {
                "name": name,
                "source": source,
                "value_name": value_name,
                "operator": operator,
                "limit": limit,
                "tolerance": tolerance,
                "violation_scale": violation_scale,
            }
        )

        used_names.add(name)

    return specifications


def evaluate_candidate_constraints(
    candidate: dict,
    constraint_specs: list[dict],
) -> None:
    """Bewertet alle Constraints eines Kandidaten."""

    constraint_results = {}
    total_violation = 0.0
    feasible = True

    for specification in constraint_specs:
        name = specification["name"]
        value_name = specification["value_name"]

        if specification["source"] == "parameter":
            source_values = candidate.get(
                "parameters",
                {},
            )
        else:
            # DD-Erweiterung: Zusatzwerte aus Postprocessing.txt
            # (evaluation.additional_values) zaehlen wie Zielfunktionen.
            source_values = {
                **candidate.get("additional_values", {}),
                **candidate.get("objectives", {}),
            }

        if value_name not in source_values:
            raise ValueError(
                f"Wert '{value_name}' für Constraint "
                f"'{name}' fehlt."
            )

        value = float(source_values[value_name])

        if not math.isfinite(value):
            raise ValueError(
                f"Constraint-Wert '{value_name}' "
                "ist nicht endlich."
            )

        limit = specification["limit"]
        tolerance = specification["tolerance"]
        operator = specification["operator"]

        if operator == "<=":
            raw_violation = max(
                0.0,
                value - limit - tolerance,
            )

        elif operator == ">=":
            raw_violation = max(
                0.0,
                limit - tolerance - value,
            )

        else:
            raw_violation = max(
                0.0,
                abs(value - limit) - tolerance,
            )

        normalized_violation = (
            raw_violation
            / specification["violation_scale"]
        )

        satisfied = raw_violation == 0.0

        if not satisfied:
            feasible = False

        total_violation += normalized_violation

        constraint_results[name] = {
            "value": value,
            "operator": operator,
            "limit": limit,
            "tolerance": tolerance,
            "satisfied": satisfied,
            "raw_violation": raw_violation,
            "normalized_violation": (
                normalized_violation
            ),
        }

    candidate["constraints"] = constraint_results
    candidate["feasible"] = feasible
    candidate["total_constraint_violation"] = (
        total_violation
    )