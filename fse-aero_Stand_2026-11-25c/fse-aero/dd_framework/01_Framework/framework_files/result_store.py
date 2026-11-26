import csv
import math
from pathlib import Path

CSV_ENCODING = "utf-8-sig"
CSV_DELIMITER = ";"
CSV_LINETERMINATOR = "\n"


def save_lineage(
    candidates: list[dict],
    result_file: Path,
) -> None:
    """Stammbaum (Team-Kopie, 21.11.2026): je Kandidat seine Eltern in
    03_Ergebnisse/stammbaum.csv - candidate_id;generation;eltern
    (Eltern mit + getrennt, leer bei Startentwuerfen). Liest das AeroTool
    fuer die Anzeige der genetischen Vielfalt. Fehler stoppen nie den Lauf."""

    try:
        result_file = Path(result_file)
        result_file.parent.mkdir(parents=True, exist_ok=True)
        neu = not (result_file.exists() and result_file.stat().st_size > 0)
        with result_file.open("a", encoding=CSV_ENCODING, newline="") as f:
            writer = csv.writer(f, delimiter=CSV_DELIMITER,
                                lineterminator=CSV_LINETERMINATOR)
            if neu:
                writer.writerow(["candidate_id", "generation", "eltern"])
            for c in candidates:
                writer.writerow([c.get("id", ""), c.get("generation", ""),
                                 "+".join(str(e) for e in c.get("parents", []) or [])])
    except Exception:  # noqa: BLE001
        pass


def save_candidates(
    candidates: list[dict],
    result_file: Path,
) -> None:
    """Speichert Kandidaten zeilenweise in einer CSV-Datei."""

    if not candidates:
        return

    result_file = Path(result_file)
    result_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    parameter_names = list(
        candidates[0]["parameters"].keys()
    )

    # Zielfunktionsnamen ermitteln
    objective_names = []

    for candidate in candidates:
        for objective_name in candidate.get(
            "objectives",
            {},
        ):
            if objective_name not in objective_names:
                objective_names.append(
                    objective_name
                )

    # Constraint-Namen ermitteln
    constraint_names = []

    for candidate in candidates:
        for constraint_name in candidate.get(
            "constraints",
            {},
        ):
            if constraint_name not in constraint_names:
                constraint_names.append(
                    constraint_name
                )

    # CSV-Spalten der Constraints erzeugen
    constraint_fieldnames = []

    for constraint_name in constraint_names:
        constraint_fieldnames.extend(
            [
                (
                    f"constraint_"
                    f"{constraint_name}_value"
                ),
                (
                    f"constraint_"
                    f"{constraint_name}_satisfied"
                ),
                (
                    f"constraint_"
                    f"{constraint_name}_violation"
                ),
            ]
        )

    # Vollständige CSV-Kopfzeile
    fieldnames = [
        "candidate_id",
        "source",
        "generation",
        *parameter_names,
        *objective_names,
        "feasible",
        "total_constraint_violation",
        *constraint_fieldnames,
        "status",
        "error",
    ]

    file_exists = (
        result_file.exists()
        and result_file.stat().st_size > 0
    )

    with result_file.open(
        "a",
        encoding=CSV_ENCODING,
        newline="",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames,
            delimiter=CSV_DELIMITER,
            lineterminator=CSV_LINETERMINATOR,
            quoting=csv.QUOTE_MINIMAL,
        )

        if not file_exists:
            writer.writeheader()

        for candidate in candidates:
            row = {
                "candidate_id": candidate["id"],
                "source": candidate["source"],
                "generation": candidate["generation"],
                "status": candidate["status"],
                "error": candidate.get("error", ""),
            }

            # Parameter und Zielfunktionen übernehmen
            row.update(candidate["parameters"])
            row.update(candidate["objectives"])

            # Zusammengefassten Constraint-Status übernehmen
            row["feasible"] = candidate.get(
                "feasible",
                "",
            )

            row["total_constraint_violation"] = (
                candidate.get(
                    "total_constraint_violation",
                    "",
                )
            )

            # Ergebnisse der einzelnen Constraints übernehmen
            for constraint_name in constraint_names:
                constraint_result = candidate.get(
                    "constraints",
                    {},
                ).get(
                    constraint_name,
                    {},
                )

                row[
                    f"constraint_{constraint_name}_value"
                ] = constraint_result.get(
                    "value",
                    "",
                )

                row[
                    f"constraint_{constraint_name}_satisfied"
                ] = constraint_result.get(
                    "satisfied",
                    "",
                )

                row[
                    f"constraint_{constraint_name}_violation"
                ] = constraint_result.get(
                    "normalized_violation",
                    "",
                )

            writer.writerow(row)

    constraint_names = []

    for candidate in candidates:
        for constraint_name in candidate.get(
            "constraints",
            {},
        ):
            if constraint_name not in constraint_names:
                constraint_names.append(constraint_name)

def save_best_from_evaluations(
    evaluations_file: Path,
    best_file: Path,
    objective_name: str,
    direction: str,
) -> dict[str, str]:
    """Ermittelt das global beste Design und speichert es."""

    direction = direction.casefold()

    if direction not in {
        "minimize",
        "maximize",
    }:
        raise ValueError(
            f"Unbekannte Optimierungsrichtung: {direction}"
        )

    if not evaluations_file.is_file():
        raise FileNotFoundError(
            f"Ergebnisdatei nicht gefunden: "
            f"{evaluations_file}"
        )

    valid_results = []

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

        if objective_name not in reader.fieldnames:
            raise ValueError(
                f"Zielfunktion '{objective_name}' "
                "ist nicht in der Ergebnisdatei enthalten."
            )

        fieldnames = reader.fieldnames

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

            raw_value = row.get(objective_name)

            if raw_value in {
                None,
                "",
            }:
                continue

            try:
                objective_value = float(raw_value)
            except ValueError:
                continue

            if not math.isfinite(objective_value):
                continue

            valid_results.append(
                (
                    objective_value,
                    row,
                )
            )

    if not valid_results:
        raise ValueError(
            "Es wurde kein zulässiges und erfolgreich "
            "bewertetes Design gefunden."
        )

    if direction == "minimize":
        best_value, best_row = min(
            valid_results,
            key=lambda result: result[0],
        )
    else:
        best_value, best_row = max(
            valid_results,
            key=lambda result: result[0],
        )

    best_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # "w" überschreibt eine eventuell vorhandene Best.csv.
    with best_file.open(
        "w",
        encoding=CSV_ENCODING,
        newline="",
    ) as output_file:
        writer = csv.DictWriter(
            output_file,
            fieldnames=fieldnames,
            delimiter=CSV_DELIMITER,
            lineterminator=CSV_LINETERMINATOR,
            quoting=csv.QUOTE_MINIMAL,
        )

        writer.writeheader()
        writer.writerow(best_row)

        writer.writeheader()
        writer.writerow(best_row)

    return best_row