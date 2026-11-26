from __future__ import annotations

import re
from numbers import Real
from pathlib import Path


def sanitize_directory_name(
    candidate_id: str,
) -> str:
    """Erzeugt einen Windows-kompatiblen Ordnernamen."""

    sanitized_name = re.sub(
        r'[^A-Za-z0-9._-]+',
        "_",
        candidate_id,
    )

    sanitized_name = sanitized_name.strip(
        " ."
    )

    if not sanitized_name:
        raise ValueError(
            f"Ungültige Kandidaten-ID: {candidate_id!r}"
        )

    return sanitized_name


def format_parameter_value(
    value,
) -> str:
    """Formatiert Parameter reproduzierbar und unabhängig vom Gebietsschema."""

    if isinstance(value, Real):
        return format(
            float(value),
            ".17g",
        )

    return str(value)


def export_candidate_parameters(
    candidates: list[dict],
    run_directory: Path,
    parameter_names: list[str],
) -> list[Path]:
    """Erzeugt für jeden Kandidaten eine Parameterdatei."""

    variants_directory = (
        run_directory
        / "02_Prozessdateien"
        / "01_Varianten"
    )

    variants_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    exported_files = []
    candidate_ids = set()

    for candidate in candidates:
        candidate_id = str(
            candidate.get("id", "")
        )

        if not candidate_id:
            raise ValueError(
                "Ein Kandidat besitzt keine ID."
            )

        if candidate_id in candidate_ids:
            raise ValueError(
                f"Doppelte Kandidaten-ID im Export: "
                f"{candidate_id}"
            )

        candidate_ids.add(candidate_id)

        directory_name = sanitize_directory_name(
            candidate_id
        )

        candidate_directory = (
            variants_directory
            / directory_name
        )

        candidate_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        parameters = candidate.get(
            "parameters",
            {},
        )

        missing_parameters = [
            parameter_name
            for parameter_name in parameter_names
            if parameter_name not in parameters
        ]

        if missing_parameters:
            raise ValueError(
                f"Kandidat '{candidate_id}' enthält "
                "nicht alle Parameter: "
                + ", ".join(missing_parameters)
            )

        parameter_lines = []

        for parameter_name in parameter_names:
            parameter_value = parameters[
                parameter_name
            ]

            formatted_value = format_parameter_value(
                parameter_value
            )

            parameter_lines.append(
                f"{parameter_name}={formatted_value}"
            )

        line_separator = "\r\n"

        parameter_content = (
            "\r\n".join(parameter_lines)
            + "\r\n"
        )

        parameter_file = (
            candidate_directory
            / "Parameter.txt"
        )

        temporary_file = (
            candidate_directory
            / "Parameter.tmp"
        )

        with temporary_file.open(
            "wb",
        ) as output_file:
            output_file.write(
                parameter_content.encode(
                    "utf-8"
                )
            )

        temporary_file.replace(
            parameter_file
        )

        written_content = (
            parameter_file.read_bytes()
        )

        if not written_content:
            raise ValueError(
                f"Parameterdatei ist leer: "
                f"{parameter_file}"
            )

        if (
            len(parameter_lines) > 1
            and b"\r\n" not in written_content
        ):
            raise ValueError(
                "Parameterdatei enthält keine "
                "Windows-Zeilenumbrüche: "
                f"{parameter_file}"
            )
        candidate["variant_directory"] = str(
            candidate_directory
        )

        candidate["parameter_file"] = str(
            parameter_file
        )

        postprocessing_file = (
            candidate_directory
            / "Postprocessing.txt"
        )

        candidate["postprocessing_file"] = str(
            postprocessing_file
        )

        candidate["status"] = (
            "waiting_for_cad_update"
        )

        exported_files.append(
            parameter_file
        )

    return exported_files