import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


EXCLUDED_DIRECTORIES = {
    ".venv",
    "__pycache__",
    ".git",
    ".pytest_cache",
}


def load_config(config_path: Path) -> dict[str, Any]:
    """Lädt und prüft die JSON-Konfiguration."""

    if not config_path.is_file():
        raise FileNotFoundError(
            f"Config-Datei wurde nicht gefunden: {config_path}"
        )

    with config_path.open("r", encoding="utf-8") as config_file:
        config = json.load(config_file)

    if "project" not in config:
        raise ValueError("Abschnitt 'project' fehlt in der Config.")

    if "initialization" not in config:
        raise ValueError("Abschnitt 'initialization' fehlt in der Config.")

    return config


def resolve_path(path_value: str, config_directory: Path) -> Path:
    """Löst absolute und relative Pfadangaben auf."""

    path = Path(path_value)

    if not path.is_absolute():
        path = config_directory / path

    return path.resolve()


def validate_project_name(project_name: str) -> None:
    """Prüft den Projektnamen auf unzulässige Windows-Zeichen."""

    invalid_characters = set('<>:"/\\|?*')

    if not project_name.strip():
        raise ValueError("Der Projektname darf nicht leer sein.")

    if any(character in invalid_characters for character in project_name):
        raise ValueError(
            f"Der Projektname enthält unzulässige Zeichen: {project_name}"
        )


def copy_framework_files(
    source_directory: Path,
    target_directory: Path,
) -> list[str]:
    """Kopiert alle grundlegenden Python-Dateien."""

    if not source_directory.is_dir():
        raise FileNotFoundError(
            f"Framework-Ordner wurde nicht gefunden: {source_directory}"
        )

    copied_files: list[str] = []

    for source_file in source_directory.rglob("*.py"):
        relative_path = source_file.relative_to(source_directory)

        if any(
            directory in EXCLUDED_DIRECTORIES
            for directory in relative_path.parts
        ):
            continue

        target_file = target_directory / relative_path
        target_file.parent.mkdir(parents=True, exist_ok=True)

        shutil.copy2(source_file, target_file)
        copied_files.append(str(relative_path))

    return copied_files


def initialize_project(config_file: str | Path) -> Path:
    """Erstellt einen neuen Durchlauf innerhalb des Projektordners."""

    config_path = Path(config_file).resolve()
    project_directory = config_path.parent
    config = load_config(config_path)

    project_name = config["project"]["name"]
    validate_project_name(project_name)

    if project_directory.name.casefold() != project_name.casefold():
        raise ValueError(
            "Projektname und Ordnername stimmen nicht überein: "
            f"Config='{project_name}', "
            f"Ordner='{project_directory.name}'"
        )

    run_type_input = config["run"]["type"].strip()

    allowed_run_types = {
        "doe": "DoE",
        "optimization": "Optimization",
    }

    run_type = allowed_run_types.get(run_type_input.casefold())

    if run_type is None:
        raise ValueError(
            "Ungültiges Verfahren in 'run.type'. "
            "Erlaubt sind: DoE, Optimization"
        )

    framework_source = resolve_path(
        config["initialization"]["framework_source_directory"],
        project_directory,
    )

    if not framework_source.is_dir():
        raise FileNotFoundError(
            f"Framework-Ordner wurde nicht gefunden: {framework_source}"
        )

    initialization_time = datetime.now().astimezone()
    timestamp = initialization_time.strftime("%d-%m-%Y_%H-%M-%S")
    base_run_name = f"{timestamp}_{run_type}"

    # Durch das direkte Erstellen wird eine Kollision sicher erkannt.
    run_directory: Path | None = None

    for counter in range(100):
        if counter == 0:
            run_name = base_run_name
        else:
            run_name = f"{base_run_name}_{counter:02d}"

        candidate = project_directory / run_name

        try:
            candidate.mkdir()
        except FileExistsError:
            continue

        run_directory = candidate
        break

    if run_directory is None:
        raise FileExistsError(
            "Es konnte kein eindeutiger Durchlaufordner erzeugt werden."
        )

    work_directory = run_directory / "01_Arbeitsdateien"
    process_directory = run_directory / "02_Prozessdateien"
    results_directory = run_directory / "03_Ergebnisse"

    try:
        work_directory.mkdir()
        process_directory.mkdir()
        results_directory.mkdir()

        copied_files = copy_framework_files(
            framework_source,
            work_directory,
        )

        # Die zentrale Config kann zwischen Durchläufen geändert werden.
        # Deshalb wird der für diesen Lauf verwendete Stand gespeichert.
        shutil.copy2(
            config_path,
            process_directory / "config_verwendet.json",
        )

        initialization_data = {
            "project_name": project_name,
            "run_name": run_directory.name,
            "run_type": run_type,
            "initialized_at": initialization_time.isoformat(),
            "source_config": str(config_path),
            "framework_source": str(framework_source),
            "project_directory": str(project_directory),
            "run_directory": str(run_directory),
            "copied_files": copied_files,
        }

        manifest_path = process_directory / "initialisierung.json"

        with manifest_path.open("w", encoding="utf-8") as manifest_file:
            json.dump(
                initialization_data,
                manifest_file,
                indent=2,
                ensure_ascii=False,
            )

    except Exception:
        # Der Durchlaufordner wurde in dieser Funktion neu erstellt.
        # Der zentrale Projektordner und die Config bleiben erhalten.
        if run_directory.exists():
            shutil.rmtree(run_directory)

        raise

    return run_directory