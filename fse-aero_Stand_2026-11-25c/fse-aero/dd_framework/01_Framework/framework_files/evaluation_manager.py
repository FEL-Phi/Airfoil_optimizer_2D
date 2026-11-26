from __future__ import annotations

import time
import math
from pathlib import Path
from constraint_manager import (
        evaluate_candidate_constraints,
)

def format_objective_value(
    value,
) -> str:
    """Formatiert einen Zielfunktionswert reproduzierbar."""

    if isinstance(value, bool):
        raise TypeError(
            "Boolesche Werte sind als Zielfunktion "
            "nicht zulässig."
        )

    numeric_value = float(value)

    if not math.isfinite(numeric_value):
        raise ValueError(
            f"Ungültiger Zielfunktionswert: {value}"
        )

    return format(
        numeric_value,
        ".17g",
    )


def create_test_postprocessing_files(
    candidates: list[dict],
    model,
    objective_names: list[str],
) -> list[Path]:
    """
    Berechnet die Test-Zielfunktionen und schreibt
    für jeden Kandidaten eine Postprocessing.txt.

    Diese Funktion wird später durch die externe
    Simulation und deren Postprocessing ersetzt.
    """

    generated_files = []

    for candidate in candidates:
        try:
            calculated_objectives = model.evaluate(
                candidate["parameters"]
            )

            if not isinstance(
                calculated_objectives,
                dict,
            ):
                raise TypeError(
                    "model.evaluate() muss ein Dictionary "
                    "mit Zielfunktionen zurückgeben."
                )

            missing_objectives = [
                objective_name
                for objective_name in objective_names
                if objective_name
                not in calculated_objectives
            ]

            if missing_objectives:
                raise ValueError(
                    f"Kandidat '{candidate['id']}': "
                    "Folgende Zielfunktionen fehlen im "
                    "Testmodell: "
                    + ", ".join(missing_objectives)
                )

            unexpected_objectives = [
                objective_name
                for objective_name
                in calculated_objectives
                if objective_name
                not in objective_names
            ]

            if unexpected_objectives:
                raise ValueError(
                    f"Kandidat '{candidate['id']}': "
                    "Das Testmodell enthält nicht "
                    "konfigurierte Zielfunktionen: "
                    + ", ".join(unexpected_objectives)
                )

            postprocessing_lines = []

            for objective_name in objective_names:
                formatted_value = (
                    format_objective_value(
                        calculated_objectives[
                            objective_name
                        ]
                    )
                )

                postprocessing_lines.append(
                    f"{objective_name}="
                    f"{formatted_value}"
                )

            line_separator = "\r\n"

            postprocessing_content = (
                "\r\n".join(
                    postprocessing_lines
                )
                + "\r\n"
            )

            postprocessing_file = Path(
                candidate[
                    "postprocessing_file"
                ]
            )

            temporary_file = (
                postprocessing_file.parent
                / "Postprocessing.tmp"
            )

            with temporary_file.open(
                "wb",
            ) as output_file:
                output_file.write(
                    postprocessing_content.encode(
                        "utf-8"
                    )
                )

            temporary_file.replace(
                postprocessing_file
            )

            written_content = (
                postprocessing_file.read_bytes()
            )

            if not written_content:
                raise ValueError(
                    "Postprocessing-Datei ist leer: "
                    f"{postprocessing_file}"
                )

            if (
                len(postprocessing_lines) > 1
                and b"\r\n"
                not in written_content
            ):
                raise ValueError(
                    "Postprocessing-Datei enthält "
                    "keine Windows-Zeilenumbrüche: "
                    f"{postprocessing_file}"
                )

            # Die berechneten Werte werden hier bewusst
            # noch nicht in den Kandidaten übernommen.
            candidate["objectives"] = {}
            candidate["status"] = (
                "postprocessing_ready"
            )
            candidate.pop("error", None)

            generated_files.append(
                postprocessing_file
            )

        except Exception as error:
            candidate["objectives"] = {}
            candidate["status"] = "failed"
            candidate["error"] = (
                "Postprocessing-Datei konnte nicht "
                f"erzeugt werden: {error}"
            )

    return generated_files


def read_postprocessing_values(
    postprocessing_file: Path,
    objective_names: list[str],
    additional_value_names: list[str] | tuple = (),
) -> tuple[dict[str, float], dict[str, float]]:
    """Liest und prüft eine Postprocessing.txt.

    DD-Erweiterung (17.11.2026): Neben den Zielfunktionen sind die unter
    evaluation.additional_values konfigurierten Messgrößen erlaubt (z. B.
    C_L für den Abtriebs-Constraint). Sie gehen NICHT in die Optimierung
    ein, nur in die Constraints. Zusatzwerte dürfen fehlen; ein Constraint,
    der einen fehlenden Wert braucht, meldet das selbst. Alles andere
    (Zielfunktion fehlt, unbekannter Name, nan/inf, doppelt) bleibt ein
    Fehler wie im Original.

    Rückgabe: (Zielfunktionen, Zusatzwerte)
    """
    if not postprocessing_file.is_file():
        raise FileNotFoundError(
            "Postprocessing-Datei fehlt: "
            f"{postprocessing_file}"
        )
    erlaubt_zusatz = {str(name) for name in additional_value_names}
    values = {}
    with postprocessing_file.open("r", encoding="utf-8-sig") as input_file:
        for line_number, raw_line in enumerate(input_file, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError(
                    f"Ungültige Zeile {line_number} in {postprocessing_file}: {line!r}"
                )
            name, value_text = line.split("=", 1)
            name = name.strip()
            value_text = value_text.strip()
            if not name:
                raise ValueError(f"Leerer Name in Zeile {line_number}.")
            if name in values:
                raise ValueError(f"Wert mehrfach vorhanden: {name}")
            try:
                value = float(value_text)
            except ValueError as error:
                raise ValueError(
                    f"'{name}' enthält keinen gültigen Zahlenwert: {value_text!r}"
                ) from error
            if not math.isfinite(value):
                raise ValueError(f"'{name}' enthält keinen endlichen Zahlenwert.")
            values[name] = value
    missing = [n for n in objective_names if n not in values]
    if missing:
        raise ValueError(
            "Folgende konfigurierte Zielfunktionen fehlen in der "
            "Postprocessing-Datei: " + ", ".join(missing)
        )
    unexpected = [n for n in values if n not in objective_names and n not in erlaubt_zusatz]
    if unexpected:
        raise ValueError(
            "Die Postprocessing-Datei enthält nicht konfigurierte Werte: "
            + ", ".join(unexpected)
            + " (Zusatzwerte unter evaluation.additional_values eintragen)"
        )
    objectives = {n: values[n] for n in objective_names}
    additional = {n: values[n] for n in values if n in erlaubt_zusatz}
    return objectives, additional


def read_postprocessing_file(
    postprocessing_file: Path,
    objective_names: list[str],
) -> dict[str, float]:
    """Wie im Original: nur Zielfunktionen, keine Zusatzwerte erlaubt."""
    objectives, _ = read_postprocessing_values(postprocessing_file, objective_names, ())
    return objectives


def evaluate_candidates(
    candidates: list[dict],
    objective_names: list[str],
    constraint_specs: list[dict],
    additional_value_names: list[str] | tuple = (),
) -> list[dict]:
    """
    Bewertet Kandidaten ausschließlich anhand
    ihrer Postprocessing.txt.
    """

    for candidate in candidates:
        if candidate.get("status") == "failed":
            continue

        try:
            postprocessing_file = Path(
                candidate["postprocessing_file"]
            )

            objectives, additional = read_postprocessing_values(
                postprocessing_file=postprocessing_file,
                objective_names=objective_names,
                additional_value_names=additional_value_names,
            )

            candidate["objectives"] = objectives
            candidate["additional_values"] = additional

            evaluate_candidate_constraints(
                candidate=candidate,
                constraint_specs=constraint_specs,
            )

            candidate["status"] = "completed"
            candidate.pop("error", None)

        except Exception as error:
            candidate["objectives"] = {}
            candidate["constraints"] = {}
            candidate["feasible"] = False
            candidate[
                "total_constraint_violation"
            ] = None
            candidate["status"] = "failed"
            candidate["error"] = str(error)

    return candidates

def wait_for_postprocessing_files(
    candidates: list[dict],
    polling_interval_seconds: float = 5.0,
    timeout_seconds: float | None = None,
) -> None:
    """Wartet auf die Ergebnisdateien aller Kandidaten."""

    if polling_interval_seconds <= 0:
        raise ValueError(
            "polling_interval_seconds muss größer "
            "als null sein."
        )

    if (
        timeout_seconds is not None
        and timeout_seconds <= 0
    ):
        raise ValueError(
            "timeout_seconds muss größer als null "
            "oder None sein."
        )

    start_time = time.monotonic()
    previous_pending_ids = None

    while True:
        failed_candidates = [
            candidate
            for candidate in candidates
            if candidate.get("status") == "failed"
        ]

        if failed_candidates:
            failure_messages = [
                (
                    f"{candidate.get('id')}: "
                    f"{candidate.get('error', 'Unbekannter Fehler')}"
                )
                for candidate in failed_candidates
            ]

            raise RuntimeError(
                "Mindestens ein Kandidat ist vor dem "
                "Einlesen fehlgeschlagen:\n"
                + "\n".join(failure_messages)
            )

        pending_candidates = [
            candidate
            for candidate in candidates
            if not Path(
                candidate["postprocessing_file"]
            ).is_file()
        ]

        if not pending_candidates:
            print(
                "Alle Postprocessing-Dateien "
                "liegen vor."
            )
            return

        pending_ids = [
            str(candidate["id"])
            for candidate in pending_candidates
        ]

        if pending_ids != previous_pending_ids:
            print(
                f"Es fehlen noch "
                f"{len(pending_candidates)} "
                "Postprocessing-Dateien:"
            )

            for candidate_id in pending_ids:
                print(f"  - {candidate_id}")

            previous_pending_ids = pending_ids

        if timeout_seconds is not None:
            elapsed_time = (
                time.monotonic()
                - start_time
            )

            if elapsed_time >= timeout_seconds:
                raise TimeoutError(
                    "Zeitüberschreitung beim Warten "
                    "auf folgende Kandidaten: "
                    + ", ".join(pending_ids)
                )

        time.sleep(
            polling_interval_seconds
        )