import argparse
import importlib.util
import sys
import traceback
import json
from datetime import datetime
from pathlib import Path

from ml_workflow.console_logger import capture_console
from ml_workflow.initializer import initialize_project
from ml_workflow.parameter_loader import (
    document_config_library,
    load_config_library,
)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Parameterbasiertes CAE-Optimierungsframework"
    )

    parser.add_argument(
        "--config",
        required=True,
        help="Pfad zur config.json der Optimierung",
    )

    return parser.parse_args()


def load_workflow_module(work_directory: Path):
    """Lädt den kopierten Workflow aus Arbeitsdateien."""

    work_directory_string = str(work_directory)

    if work_directory_string not in sys.path:
        sys.path.insert(0, work_directory_string)

    workflow_path = work_directory / "workflow.py"

    specification = importlib.util.spec_from_file_location(
        "run_workflow",
        workflow_path,
    )

    if specification is None or specification.loader is None:
        raise ImportError(
            f"Workflow konnte nicht geladen werden: {workflow_path}"
        )

    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)

    if not hasattr(module, "run"):
        raise AttributeError(
            "workflow.py enthält keine Funktion 'run'."
        )

    return module


def main() -> int:
    arguments = parse_arguments()

    try:
        run_directory = initialize_project(arguments.config)
    except Exception as error:
        print(f"Initialisierung fehlgeschlagen: {error}")
        return 1

    process_directory = run_directory / "02_Prozessdateien"
    log_path = process_directory / "LOG"

    with capture_console(log_path):
        print(
            "Ausführung gestartet:",
            datetime.now().astimezone().isoformat(),
        )
        print("Initialisierung erfolgreich.")
        print(f"Durchlaufordner: {run_directory}")

        try:
            config_snapshot = (
                process_directory
                / "config_verwendet.json"
            )

            # Parameter und Zielfunktionen laden
            config_library = load_config_library(
                config_snapshot
            )

            # Importierte Parameter dokumentieren
            manifest_path = (
                process_directory
                / "initialisierung.json"
            )

            document_config_library(
                config_library=config_library,
                manifest_path=manifest_path,
            )

            print("Parameter erfolgreich extrahiert.")

            for parameter in config_library.parameters.values():
                print(
                    f"Parameter '{parameter.name}': "
                    f"Start={parameter.start_value}, "
                    f"Minimum={parameter.minimum}, "
                    f"Maximum={parameter.maximum}"
                )

            # Vollständige Config für die Ablaufsteuerung laden
            work_directory = (
                run_directory
                / "01_Arbeitsdateien"
            )

            with config_snapshot.open(
                "r",
                encoding="utf-8",
            ) as config_file:
                execution_config = json.load(
                    config_file
                )

            # Kopierten Workflow laden
            workflow_module = load_workflow_module(
                work_directory
            )

            # DoE oder Optimierung starten
            results = workflow_module.run(
                execution_config=execution_config,
                config_library=config_library,
                run_directory=run_directory,
            )

            print(f"Ergebnisse: {results}")
            print("Ausführung erfolgreich.")

        except Exception as error:
            print(f"Ausführung fehlgeschlagen: {error}")
            traceback.print_exc()
            return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())