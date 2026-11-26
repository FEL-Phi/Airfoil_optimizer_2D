from __future__ import annotations

import os
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path


def write_test_indicator(
    indicator_file: Path,
    stage_name: str,
    candidate_id: str,
) -> None:
    """Erzeugt eine Indikatordatei für den Testbetrieb."""

    content = (
        f"stage={stage_name}\n"
        f"candidate_id={candidate_id}\n"
        "status=completed\n"
        "mode=test_model\n"
        f"timestamp={datetime.now().astimezone().isoformat()}\n"
    )

    temporary_file = Path(
        str(indicator_file) + ".tmp"
    )

    with temporary_file.open(
        "w",
        encoding="utf-8",
        newline="\n",
    ) as output_file:
        output_file.write(content)

    temporary_file.replace(
        indicator_file
    )


def create_command(
    command_template: list,
    candidate: dict,
    indicator_file: Path,
    process_config: dict,
) -> list[str]:
    """Ersetzt die Platzhalter im externen Befehl."""

    variant_directory = Path(
        candidate["variant_directory"]
    )

    parameter_file = Path(
        candidate["parameter_file"]
    )

    output_file_name = str(
        process_config.get(
            "output_file",
            "",
        )
    )

    if output_file_name:
        output_file = (
            variant_directory
            / output_file_name
        )
    else:
        output_file = ""

    placeholders = {
        "candidate_id": str(
            candidate["id"]
        ),
        "variant_directory": str(
            variant_directory
        ),
        "parameter_file": str(
            parameter_file
        ),
        "indicator_file": str(
            indicator_file
        ),
        "output_file": str(
            output_file
        ),
    }

    try:
        command = [
            str(command_part).format(
                **placeholders
            )
            for command_part
            in command_template
        ]
    except KeyError as error:
        raise ValueError(
            "Unbekannter Platzhalter im "
            f"Prozessbefehl: {error}"
        ) from error

    unresolved_placeholders = [
        command_part
        for command_part in command
        if "REPLACE_WITH_" in command_part
    ]

    if unresolved_placeholders:
        raise ValueError(
            "Der externe Prozessbefehl enthält "
            "noch Platzhalter: "
            + ", ".join(
                unresolved_placeholders
            )
        )

    return command


def wait_for_indicator(
    indicator_file: Path,
    process,
    polling_interval_seconds: float,
    timeout_seconds: float | None,
    stage_name: str,
    candidate_id: str,
) -> None:
    """Wartet auf die Indikatordatei eines Prozesses."""

    start_time = time.monotonic()

    print(
        f"Kandidat '{candidate_id}': "
        f"Warte auf {indicator_file.name}."
    )

    while not indicator_file.is_file():
        if process is not None:
            return_code = process.poll()

            if (
                return_code is not None
                and return_code != 0
            ):
                raise RuntimeError(
                    f"Prozess '{stage_name}' für "
                    f"Kandidat '{candidate_id}' wurde "
                    f"mit Rückgabecode {return_code} "
                    "beendet."
                )

        if timeout_seconds is not None:
            elapsed_time = (
                time.monotonic()
                - start_time
            )

            if elapsed_time >= timeout_seconds:
                raise TimeoutError(
                    f"Zeitüberschreitung bei "
                    f"'{stage_name}' für Kandidat "
                    f"'{candidate_id}'. Erwartete Datei: "
                    f"{indicator_file}"
                )

        time.sleep(
            polling_interval_seconds
        )

    print(
        f"Kandidat '{candidate_id}': "
        f"{indicator_file.name} erkannt."
    )


def terminate_external_process(process) -> None:
    """Beendet bei Fehler/Timeout den gestarteten Prozess und seine Kinder.

    Unter POSIX wird der separat gestartete Prozessgruppe signalisiert.
    Unter Windows wird `taskkill /T` verwendet. Prozessstarts, die sich
    absichtlich davon abkoppeln, muessen im jeweiligen Solver-Makro
    gesondert behandelt werden.
    """
    if process is None or process.poll() is not None:
        return

    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        try:
            if os.name != "nt" and process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            elif process.poll() is None:
                process.kill()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def execute_process_stage(
    candidates: list[dict],
    stage_name: str,
    process_config: dict,
) -> None:
    """
    Führt eine CAD- oder Simulationsstufe aus
    und wartet auf die jeweilige Indikatordatei.
    """

    process_mode = str(
        process_config.get(
            "mode",
            "test_model",
        )
    ).strip().casefold()

    indicator_file_name = str(
        process_config["indicator_file"]
    )

    polling_interval_seconds = float(
        process_config.get(
            "polling_interval_seconds",
            5.0,
        )
    )

    timeout_value = process_config.get(
        "timeout_seconds",
        None,
    )

    if timeout_value is None:
        timeout_seconds = None
    else:
        timeout_seconds = float(
            timeout_value
        )

    if polling_interval_seconds <= 0:
        raise ValueError(
            f"{stage_name}.polling_interval_seconds "
            "muss größer als null sein."
        )

    if (
        timeout_seconds is not None
        and timeout_seconds <= 0
    ):
        raise ValueError(
            f"{stage_name}.timeout_seconds muss "
            "größer als null oder null sein."
        )

    # Auf Simulationsstufen wird standardmaessig auch das Ende des
    # gestarteten Batch-Prozesses abgewartet. So bleibt die Obergrenze
    # paralleler Solverprozesse auch nach dem Flag-Signal wirksam.
    wait_for_process_exit = process_config.get(
        "wait_for_process_exit", stage_name == "simulation"
    )
    if not isinstance(wait_for_process_exit, bool):
        raise ValueError(
            f"{stage_name}.wait_for_process_exit muss true/false sein."
        )

    for candidate in candidates:
        candidate_id = str(
            candidate["id"]
        )

        variant_directory = Path(
            candidate["variant_directory"]
        )

        indicator_file = (
            variant_directory
            / indicator_file_name
        )

        candidate[
            f"{stage_name}_indicator_file"
        ] = str(indicator_file)

        process = None
        started_at = time.monotonic()

        try:
            if process_mode == "test_model":
                print(
                    f"Kandidat '{candidate_id}': "
                    f"{stage_name} wird im "
                    "Testmodus ausgeführt."
                )

                write_test_indicator(
                    indicator_file=indicator_file,
                    stage_name=stage_name,
                    candidate_id=candidate_id,
                )

            elif process_mode == "external":
                if indicator_file.is_file():
                    print(
                        f"Kandidat '{candidate_id}': "
                        f"{indicator_file.name} liegt "
                        "bereits vor."
                    )

                else:
                    command_template = (
                        process_config.get(
                            "command"
                        )
                    )

                    if (
                        not isinstance(
                            command_template,
                            list,
                        )
                        or not command_template
                    ):
                        raise ValueError(
                            f"Für '{stage_name}' wurde "
                            "kein gültiger externer "
                            "Befehl konfiguriert."
                        )

                    command = create_command(
                        command_template=(
                            command_template
                        ),
                        candidate=candidate,
                        indicator_file=(
                            indicator_file
                        ),
                        process_config=(
                            process_config
                        ),
                    )

                    print(
                        f"Kandidat '{candidate_id}': "
                        f"Starte externen Prozess "
                        f"'{stage_name}'."
                    )

                    process = subprocess.Popen(
                        command,
                        cwd=variant_directory,
                        start_new_session=(os.name != "nt"),
                        creationflags=(
                            subprocess.CREATE_NEW_PROCESS_GROUP
                            if os.name == "nt" else 0
                        ),
                    )

            else:
                raise ValueError(
                    f"Unbekannter Modus für "
                    f"'{stage_name}': {process_mode}. "
                    "Erlaubt sind 'test_model' und "
                    "'external'."
                )

            wait_for_indicator(
                indicator_file=indicator_file,
                process=process,
                polling_interval_seconds=(
                    polling_interval_seconds
                ),
                timeout_seconds=timeout_seconds,
                stage_name=stage_name,
                candidate_id=candidate_id,
            )

            if process is not None and wait_for_process_exit:
                if timeout_seconds is None:
                    remaining = None
                else:
                    remaining = timeout_seconds - (time.monotonic() - started_at)
                    if remaining <= 0:
                        raise TimeoutError(
                            f"{stage_name} fuer '{candidate_id}': "
                            "Zeitlimit vor Prozessende erreicht."
                        )
                try:
                    exit_code = process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as error:
                    raise TimeoutError(
                        f"{stage_name} fuer '{candidate_id}': "
                        "Indikatordatei vorhanden, Prozess beendet sich nicht."
                    ) from error
                if exit_code != 0:
                    raise RuntimeError(
                        f"{stage_name} fuer '{candidate_id}': "
                        f"Prozess endete mit Code {exit_code}."
                    )

            candidate[
                f"{stage_name}_status"
            ] = "completed"

            candidate["status"] = (
                f"{stage_name}_completed"
            )

        except Exception as error:
            terminate_external_process(process)
            candidate[
                f"{stage_name}_status"
            ] = "failed"

            candidate["status"] = "failed"
            candidate["error"] = str(error)

            raise RuntimeError(
                f"Prozessstufe '{stage_name}' "
                f"für Kandidat '{candidate_id}' "
                "ist fehlgeschlagen."
            ) from error