from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import median
from result_store import (
    CSV_DELIMITER,
    CSV_ENCODING,
)

import matplotlib

# Erzeugt Diagramme ohne grafische Benutzeroberfläche.
matplotlib.use("Agg")

import matplotlib.pyplot as plt


def load_objective_values(
    evaluations_file: Path,
    objective_name: str,
) -> list[dict]:
    """Lädt alle erfolgreich berechneten Zielfunktionswerte."""

    records = []

    with evaluations_file.open(
        "r",
        encoding=CSV_ENCODING,
        newline="",
    ) as input_file:
        reader = csv.DictReader(
            input_file,
            delimiter=CSV_DELIMITER,
        )

        for evaluation_index, row in enumerate(
            reader,
            start=1,
        ):
            if row.get("status") != "completed":
                continue

            raw_value = row.get(objective_name)

            if raw_value in {
                None,
                "",
            }:
                continue

            try:
                objective_value = float(raw_value)
                generation = int(
                    row.get("generation", 0)
                )
            except ValueError:
                continue

            if not math.isfinite(objective_value):
                continue

            records.append(
                {
                    "evaluation": evaluation_index,
                    "generation": generation,
                    "value": objective_value,
                    "candidate_id": row.get(
                        "candidate_id",
                        "",
                    ),
                }
            )

    if not records:
        raise ValueError(
            f"Keine gültigen Werte für "
            f"'{objective_name}' gefunden."
        )

    return records


def calculate_best_so_far(
    values: list[float],
    direction: str,
) -> list[float]:
    """Berechnet den bis dahin besten Wert."""

    best_values = []
    current_best = None

    for value in values:
        if current_best is None:
            current_best = value
        elif direction == "minimize":
            current_best = min(
                current_best,
                value,
            )
        else:
            current_best = max(
                current_best,
                value,
            )

        best_values.append(current_best)

    return best_values


def create_optimization_plot(
    records: list[dict],
    objective_name: str,
    direction: str,
    output_file: Path,
    dpi: int,
) -> None:
    """Erzeugt Konvergenzdiagramm und Generationsboxplot."""

    values_by_generation = defaultdict(list)

    for record in records:
        values_by_generation[
            record["generation"]
        ].append(record["value"])

    generations = sorted(
        values_by_generation
    )

    generation_values = [
        values_by_generation[generation]
        for generation in generations
    ]

    if direction == "minimize":
        generation_best = [
            min(values)
            for values in generation_values
        ]
    else:
        generation_best = [
            max(values)
            for values in generation_values
        ]

    global_best = calculate_best_so_far(
        generation_best,
        direction,
    )

    generation_median = [
        median(values)
        for values in generation_values
    ]

    figure, axes = plt.subplots(
        1,
        2,
        figsize=(14, 5.5),
    )

    convergence_axis = axes[0]

    # Einzelne berechnete Designs im Hintergrund
    convergence_axis.scatter(
        [
            record["generation"]
            for record in records
        ],
        [
            record["value"]
            for record in records
        ],
        color="#A6A6A6",
        alpha=0.45,
        s=28,
        label="Einzeldesigns",
    )

    convergence_axis.plot(
        generations,
        generation_median,
        color="#ED7D31",
        marker="o",
        linestyle="--",
        linewidth=1.8,
        label="Median der Generation",
    )

    convergence_axis.plot(
        generations,
        generation_best,
        color="#4472C4",
        marker="o",
        linewidth=2.0,
        label="Bestwert der Generation",
    )

    convergence_axis.plot(
        generations,
        global_best,
        color="#70AD47",
        marker="s",
        linewidth=2.5,
        label="Globaler Bestwert",
    )

    convergence_axis.set_title(
        "Konvergenzverhalten"
    )
    convergence_axis.set_xlabel("Generation")
    convergence_axis.set_ylabel(objective_name)
    convergence_axis.grid(
        True,
        alpha=0.3,
    )
    convergence_axis.legend()

    boxplot_axis = axes[1]

    boxplot = boxplot_axis.boxplot(
        generation_values,
        tick_labels=[
            str(generation)
            for generation in generations
        ],
        patch_artist=True,
        showmeans=True,
    )

    for box in boxplot["boxes"]:
        box.set_facecolor("#D9E2F3")
        box.set_edgecolor("#4472C4")

    boxplot_axis.set_title(
        "Verteilung je Generation"
    )
    boxplot_axis.set_xlabel("Generation")
    boxplot_axis.set_ylabel(objective_name)
    boxplot_axis.grid(
        True,
        axis="y",
        alpha=0.3,
    )

    final_best = global_best[-1]

    figure.suptitle(
        f"{objective_name}: "
        f"globaler Bestwert = {final_best:.6g}",
        fontsize=14,
    )

    figure.tight_layout()

    figure.savefig(
        output_file,
        dpi=dpi,
        bbox_inches="tight",
    )

    plt.close(figure)


def create_doe_plot(
    records: list[dict],
    objective_name: str,
    direction: str,
    output_file: Path,
    dpi: int,
) -> None:
    """Erzeugt Fortschritts- und Verteilungsdiagramm für DoE."""

    evaluations = [
        record["evaluation"]
        for record in records
    ]

    values = [
        record["value"]
        for record in records
    ]

    best_values = calculate_best_so_far(
        values,
        direction,
    )

    figure, axes = plt.subplots(
        1,
        2,
        figsize=(14, 5.5),
    )

    progress_axis = axes[0]

    progress_axis.scatter(
        evaluations,
        values,
        color="#A6A6A6",
        s=35,
        label="DoE-Punkt",
    )

    progress_axis.plot(
        evaluations,
        best_values,
        color="#70AD47",
        marker="o",
        linewidth=2.5,
        label="Bester Wert bis dahin",
    )

    progress_axis.set_title(
        "Bestwert bei wachsendem Stichprobenumfang"
    )
    progress_axis.set_xlabel(
        "Auswertungsreihenfolge"
    )
    progress_axis.set_ylabel(objective_name)
    progress_axis.grid(
        True,
        alpha=0.3,
    )
    progress_axis.legend()

    boxplot_axis = axes[1]

    boxplot = boxplot_axis.boxplot(
        [values],
        tick_labels=["DoE"],
        patch_artist=True,
        showmeans=True,
    )

    for box in boxplot["boxes"]:
        box.set_facecolor("#D9E2F3")
        box.set_edgecolor("#4472C4")

    boxplot_axis.set_title(
        "Verteilung der DoE-Ergebnisse"
    )
    boxplot_axis.set_ylabel(objective_name)
    boxplot_axis.grid(
        True,
        axis="y",
        alpha=0.3,
    )

    figure.suptitle(
        f"{objective_name}: "
        f"bester DoE-Wert = {best_values[-1]:.6g}",
        fontsize=14,
    )

    figure.tight_layout()

    figure.savefig(
        output_file,
        dpi=dpi,
        bbox_inches="tight",
    )

    plt.close(figure)


def create_result_plots(
    evaluations_file: Path,
    output_directory: Path,
    objectives: list[dict],
    run_type: str,
    dpi: int = 180,
) -> list[Path]:
    """Erzeugt Ergebnisdiagramme für alle Zielfunktionen."""

    output_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    created_files = []
    multiple_objectives = len(objectives) > 1

    for objective in objectives:
        objective_name = objective["name"]

        direction = str(
            objective.get(
                "direction",
                "minimize",
            )
        ).casefold()

        if direction not in {
            "minimize",
            "maximize",
        }:
            raise ValueError(
                f"Unbekannte Richtung für "
                f"'{objective_name}': {direction}"
            )

        records = load_objective_values(
            evaluations_file,
            objective_name,
        )

        if multiple_objectives:
            safe_name = re.sub(
                r"[^A-Za-z0-9_-]+",
                "_",
                objective_name,
            )

            output_file = (
                output_directory
                / f"Convergence_{safe_name}.png"
            )
        else:
            output_file = (
                output_directory
                / "Convergence.png"
            )

        if run_type.casefold() == "optimization":
            create_optimization_plot(
                records=records,
                objective_name=objective_name,
                direction=direction,
                output_file=output_file,
                dpi=dpi,
            )
        elif run_type.casefold() == "doe":
            create_doe_plot(
                records=records,
                objective_name=objective_name,
                direction=direction,
                output_file=output_file,
                dpi=dpi,
            )
        else:
            raise ValueError(
                f"Unbekannter Durchlauftyp: {run_type}"
            )

        created_files.append(output_file)

    return created_files

def create_pareto_plot(
    evaluations_file: Path,
    pareto_file: Path,
    output_file: Path,
    objectives: list[dict],
    best_file: Path | None = None,
    dpi: int = 180,
) -> Path | None:
    """Erzeugt ein Pareto-Diagramm für zwei Zielfunktionen."""

    if len(objectives) != 2:
        return None

    first_name = objectives[0]["name"]
    second_name = objectives[1]["name"]

    def read_points(
        input_file: Path,
    ) -> list[tuple[float, float, str]]:
        points = []

        with input_file.open(
            "r",
            encoding=CSV_ENCODING,
            newline="",
        ) as file:
            reader = csv.DictReader(
                file,
                delimiter=CSV_DELIMITER,
                )

            for row in reader:
                if (
                    input_file == evaluations_file
                    and row.get("status") != "completed"
                ):
                    continue

                try:
                    first_value = float(row[first_name])
                    second_value = float(row[second_name])
                except (KeyError, TypeError, ValueError):
                    continue

                points.append(
                    (
                        first_value,
                        second_value,
                        row.get("candidate_id", ""),
                    )
                )

        return points

    all_points = read_points(
        evaluations_file
    )
    pareto_points = read_points(
        pareto_file
    )

    figure, axis = plt.subplots(
        figsize=(8, 6),
    )

    axis.scatter(
        [point[0] for point in all_points],
        [point[1] for point in all_points],
        color="#A6A6A6",
        alpha=0.5,
        s=35,
        label="Bewertete Designs",
    )

    axis.scatter(
        [point[0] for point in pareto_points],
        [point[1] for point in pareto_points],
        color="#4472C4",
        s=65,
        label="Pareto-optimale Designs",
    )

    if (
        best_file is not None
        and best_file.is_file()
    ):
        preferred_points = read_points(
            best_file
        )

        if preferred_points:
            preferred = preferred_points[0]

            axis.scatter(
                [preferred[0]],
                [preferred[1]],
                color="#ED7D31",
                marker="*",
                s=220,
                label="Gewichtete Vorzugslösung",
                zorder=5,
            )

            axis.annotate(
                preferred[2],
                xy=(
                    preferred[0],
                    preferred[1],
                ),
                xytext=(8, 8),
                textcoords="offset points",
            )

    first_direction = objectives[0].get(
        "direction",
        "minimize",
    )
    second_direction = objectives[1].get(
        "direction",
        "minimize",
    )

    axis.set_xlabel(
        f"{first_name} ({first_direction})"
    )
    axis.set_ylabel(
        f"{second_name} ({second_direction})"
    )
    axis.set_title("Pareto-Front")
    axis.grid(True, alpha=0.3)
    axis.legend()

    figure.tight_layout()

    figure.savefig(
        output_file,
        dpi=dpi,
        bbox_inches="tight",
    )

    plt.close(figure)

    return output_file

def create_parallel_coordinates_plot(
    pareto_file: Path,
    output_file: Path,
    objectives: list[dict],
    best_file: Path | None = None,
    dpi: int = 180,
) -> Path | None:
    """Visualisiert Pareto-Lösungen ab drei Zielfunktionen."""

    if len(objectives) < 3:
        return None

    pareto_rows = []

    with pareto_file.open(
        "r",
        encoding=CSV_ENCODING,
        newline="",
    ) as input_file:
        reader = csv.DictReader(
            input_file,
            delimiter=CSV_DELIMITER,
        )

        for row in reader:
            values = []
            valid = True

            for objective in objectives:
                try:
                    value = float(
                        row[objective["name"]]
                    )
                except (
                    KeyError,
                    TypeError,
                    ValueError,
                ):
                    valid = False
                    break

                if not math.isfinite(value):
                    valid = False
                    break

                values.append(value)

            if valid:
                pareto_rows.append(
                    {
                        "candidate_id": row.get(
                            "candidate_id",
                            "",
                        ),
                        "values": values,
                    }
                )

    if not pareto_rows:
        raise ValueError(
            "Pareto.csv enthält keine gültigen "
            "Mehrzielergebnisse."
        )

    preferred_candidate_id = None

    if (
        best_file is not None
        and best_file.is_file()
    ):
        with best_file.open(
            "r",
            encoding=CSV_ENCODING,
            newline="",
        ) as input_file:
            reader = csv.DictReader(
                input_file,
                delimiter=CSV_DELIMITER,
            )

            preferred_row = next(
                reader,
                None,
            )

            if preferred_row is not None:
                preferred_candidate_id = (
                    preferred_row.get(
                        "candidate_id"
                    )
                )

    minimum_values = []
    maximum_values = []

    for objective_index in range(
        len(objectives)
    ):
        objective_values = [
            row["values"][objective_index]
            for row in pareto_rows
        ]

        minimum_values.append(
            min(objective_values)
        )
        maximum_values.append(
            max(objective_values)
        )

    normalized_rows = []

    for row in pareto_rows:
        normalized_values = []

        for objective_index, objective in enumerate(
            objectives
        ):
            value = row["values"][objective_index]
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

            normalized_values.append(
                normalized_value
            )

        normalized_rows.append(
            {
                "candidate_id": row["candidate_id"],
                "values": normalized_values,
            }
        )

    raw_weights = [
        float(objective.get("weight", 1.0))
        for objective in objectives
    ]

    weight_sum = sum(raw_weights)

    if weight_sum > 0:
        normalized_weights = [
            weight / weight_sum
            for weight in raw_weights
        ]
    else:
        normalized_weights = [
            0.0
            for _ in raw_weights
        ]

    axis_positions = list(
        range(len(objectives))
    )

    figure_width = max(
        9.0,
        1.8 * len(objectives),
    )

    figure, axis = plt.subplots(
        figsize=(figure_width, 6),
    )

    for row in normalized_rows:
        if (
            row["candidate_id"]
            == preferred_candidate_id
        ):
            continue

        axis.plot(
            axis_positions,
            row["values"],
            color="#4472C4",
            alpha=0.25,
            linewidth=1.2,
        )

    preferred_row = next(
        (
            row
            for row in normalized_rows
            if row["candidate_id"]
            == preferred_candidate_id
        ),
        None,
    )

    if preferred_row is not None:
        axis.plot(
            axis_positions,
            preferred_row["values"],
            color="#ED7D31",
            marker="o",
            linewidth=3.0,
            markersize=7,
            label=(
                "Gewichtete Vorzugslösung: "
                f"{preferred_candidate_id}"
            ),
        )

    axis_labels = [
        (
            f"{objective['name']}\n"
            f"Gewicht: "
            f"{normalized_weights[index]:.2f}"
        )
        for index, objective in enumerate(
            objectives
        )
    ]

    axis.set_xticks(axis_positions)
    axis.set_xticklabels(
        axis_labels,
        rotation=15,
        ha="right",
    )

    axis.set_ylim(-0.05, 1.05)
    axis.set_ylabel(
        "Normierter Zielverlust "
        "(0 = bester Wert, 1 = ungünstigster Wert)"
    )
    axis.set_title(
        "Pareto-Lösungen im Parallelkoordinatendiagramm"
    )
    axis.grid(
        True,
        axis="y",
        alpha=0.3,
    )

    if preferred_row is not None:
        axis.legend()

    figure.tight_layout()

    figure.savefig(
        output_file,
        dpi=dpi,
        bbox_inches="tight",
    )

    plt.close(figure)

    return output_file