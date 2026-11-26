from __future__ import annotations

import csv
import math
from pathlib import Path

from result_store import (
    CSV_DELIMITER,
    CSV_ENCODING,
    CSV_LINETERMINATOR,
)


def dominates(
    first_values: list[float],
    second_values: list[float],
) -> bool:
    """Prüft Dominanz für bereits minimierungsgerecht transformierte Werte."""

    no_worse = all(
        first <= second
        for first, second in zip(
            first_values,
            second_values,
        )
    )

    strictly_better = any(
        first < second
        for first, second in zip(
            first_values,
            second_values,
        )
    )

    return no_worse and strictly_better


def transform_for_minimization(
    values: list[float],
    objectives: list[dict],
) -> list[float]:
    """Transformiert Maximierungsziele für die Dominanzprüfung."""

    transformed = []

    for value, objective in zip(
        values,
        objectives,
    ):
        direction = str(
            objective.get(
                "direction",
                "minimize",
            )
        ).casefold()

        if direction == "minimize":
            transformed.append(value)
        elif direction == "maximize":
            transformed.append(-value)
        else:
            raise ValueError(
                f"Unbekannte Richtung für "
                f"'{objective['name']}': {direction}"
            )

    return transformed


def read_completed_results(
    evaluations_file: Path,
    objectives: list[dict],
) -> tuple[list[str], list[dict]]:
    """Lädt Designs mit vollständig gültigen Zielfunktionen."""

    entries = []

    with evaluations_file.open(
        "r",
        encoding=CSV_ENCODING,
        newline="",
    ) as input_file:
        reader = csv.DictReader(
            input_file,
            delimiter=CSV_DELIMITER,
        )

        if reader.fieldnames is None:
            raise ValueError(
                "Die Ergebnisdatei enthält keine Kopfzeile."
            )

        fieldnames = list(reader.fieldnames)

        for row in reader:
            if row.get("status") != "completed":
                continue

            feasible_value = str(
                row.get("feasible", "true")
            ).strip().casefold()

            if feasible_value not in {
                "true",
                "1",
                "yes",
                "ja",
            }:
                continue

            values = []
            valid = True

            for objective in objectives:
                raw_value = row.get(
                    objective["name"]
                )

                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    valid = False
                    break

                if not math.isfinite(value):
                    valid = False
                    break

                values.append(value)

            if not valid:
                continue

            entries.append(
                {
                    "row": row,
                    "values": values,
                    "minimization_values": (
                        transform_for_minimization(
                            values,
                            objectives,
                        )
                    ),
                }
            )

    if not entries:
        raise ValueError(
            "Es wurden keine vollständig gültigen "
            "Mehrzielergebnisse gefunden."
        )

    return fieldnames, entries


def find_pareto_entries(
    entries: list[dict],
) -> list[dict]:
    """Ermittelt die global nicht dominierten Designs."""

    pareto_entries = []

    for candidate_index, candidate in enumerate(
        entries
    ):
        is_dominated = False

        for comparison_index, comparison in enumerate(
            entries
        ):
            if candidate_index == comparison_index:
                continue

            if dominates(
                comparison["minimization_values"],
                candidate["minimization_values"],
            ):
                is_dominated = True
                break

        if not is_dominated:
            pareto_entries.append(candidate)

    return pareto_entries


def calculate_preference_scores(
    pareto_entries: list[dict],
    objectives: list[dict],
) -> list[dict]:
    """Berechnet gewichtete Werte nach Pareto-Min-Max-Normierung."""

    raw_weights = [
        float(objective.get("weight", 1.0))
        for objective in objectives
    ]

    if any(weight < 0.0 for weight in raw_weights):
        raise ValueError(
            "Zielfunktionsgewichte dürfen nicht negativ sein."
        )

    weight_sum = sum(raw_weights)

    if weight_sum <= 0.0:
        raise ValueError(
            "Mindestens ein Zielfunktionsgewicht "
            "muss größer als null sein."
        )

    weights = [
        weight / weight_sum
        for weight in raw_weights
    ]

    minimum_values = []
    maximum_values = []

    for objective_index in range(
        len(objectives)
    ):
        objective_values = [
            entry["values"][objective_index]
            for entry in pareto_entries
        ]

        minimum_values.append(
            min(objective_values)
        )
        maximum_values.append(
            max(objective_values)
        )

    scored_entries = []

    for entry in pareto_entries:
        result_row = dict(entry["row"])
        score = 0.0

        for objective_index, objective in enumerate(
            objectives
        ):
            value = entry["values"][objective_index]
            minimum = minimum_values[objective_index]
            maximum = maximum_values[objective_index]

            value_range = maximum - minimum

            if value_range == 0.0:
                normalized_value = 0.0
            elif (
                objective.get(
                    "direction",
                    "minimize",
                ).casefold()
                == "minimize"
            ):
                normalized_value = (
                    (value - minimum)
                    / value_range
                )
            else:
                normalized_value = (
                    (maximum - value)
                    / value_range
                )

            score += (
                weights[objective_index]
                * normalized_value
            )

            result_row[
                f"normalized_{objective['name']}"
            ] = normalized_value

        result_row["pareto_rank"] = 1
        result_row["preference_score"] = score

        scored_entries.append(result_row)

    scored_entries.sort(
        key=lambda row: float(
            row["preference_score"]
        )
    )

    return scored_entries


def write_csv(
    output_file: Path,
    fieldnames: list[str],
    rows: list[dict],
) -> None:
    output_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with output_file.open(
        "w",
        encoding=CSV_ENCODING,
        newline="",
    ) as output:
        writer = csv.DictWriter(
            output,
            fieldnames=fieldnames,
            delimiter=CSV_DELIMITER,
            lineterminator=CSV_LINETERMINATOR,
            quoting=csv.QUOTE_MINIMAL,
        )

        writer.writeheader()
        writer.writerows(rows)


def create_multiobjective_results(
    evaluations_file: Path,
    output_directory: Path,
    objectives: list[dict],
    preference_config: dict,
) -> dict:
    """Erzeugt Pareto.csv und optional Best.csv."""

    fieldnames, entries = read_completed_results(
        evaluations_file,
        objectives,
    )

    pareto_entries = find_pareto_entries(
        entries
    )

    preference_enabled = bool(
        preference_config.get(
            "enabled",
            False,
        )
    )

    pareto_file = (
        output_directory
        / "Pareto.csv"
    )

    if preference_enabled:
        method = str(
            preference_config.get(
                "method",
                "weighted_sum",
            )
        ).casefold()

        normalization = str(
            preference_config.get(
                "normalization",
                "pareto_min_max",
            )
        ).casefold()

        if method != "weighted_sum":
            raise ValueError(
                f"Unbekannte Vorzugsmethode: {method}"
            )

        if normalization != "pareto_min_max":
            raise ValueError(
                f"Unbekannte Normalisierung: "
                f"{normalization}"
            )

        pareto_rows = calculate_preference_scores(
            pareto_entries,
            objectives,
        )

        additional_fields = [
            "pareto_rank",
            *[
                f"normalized_{objective['name']}"
                for objective in objectives
            ],
            "preference_score",
        ]

        pareto_fieldnames = [
            *fieldnames,
            *additional_fields,
        ]

        write_csv(
            pareto_file,
            pareto_fieldnames,
            pareto_rows,
        )

        best_file = (
            output_directory
            / "Best.csv"
        )

        write_csv(
            best_file,
            pareto_fieldnames,
            [pareto_rows[0]],
        )

        return {
            "pareto_file": str(pareto_file),
            "pareto_count": len(pareto_rows),
            "best_file": str(best_file),
            "preferred_candidate": pareto_rows[0],
        }

    pareto_rows = []

    for entry in pareto_entries:
        row = dict(entry["row"])
        row["pareto_rank"] = 1
        pareto_rows.append(row)

    pareto_fieldnames = [
        *fieldnames,
        "pareto_rank",
    ]

    write_csv(
        pareto_file,
        pareto_fieldnames,
        pareto_rows,
    )

    return {
        "pareto_file": str(pareto_file),
        "pareto_count": len(pareto_rows),
        "best_file": None,
        "preferred_candidate": None,
    }