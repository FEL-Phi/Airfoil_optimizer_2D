import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ParameterDefinition:
    name: str
    start_value: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class ObjectiveDefinition:
    name: str
    direction: str
    function: str


@dataclass(frozen=True)
class ConfigLibrary:
    parameters: Mapping[str, ParameterDefinition]
    objectives: Mapping[str, ObjectiveDefinition]

    @property
    def start_values(self) -> dict[str, float]:
        return {
            name: parameter.start_value
            for name, parameter in self.parameters.items()
        }

    @property
    def objective_names(self) -> list[str]:
        return list(self.objectives)


def load_config_library(config_path: str | Path) -> ConfigLibrary:
    """Lädt Parameter und Zielfunktionen aus der Config."""

    path = Path(config_path).resolve()

    with path.open("r", encoding="utf-8") as config_file:
        config = json.load(config_file)

    parameter_entries = config.get("parameters", [])
    objective_entries = config.get("objectives", [])

    if not isinstance(parameter_entries, list):
        raise ValueError("'parameters' muss eine Liste sein.")

    if not isinstance(objective_entries, list):
        raise ValueError("'objectives' muss eine Liste sein.")

    parameters: dict[str, ParameterDefinition] = {}

    for entry in parameter_entries:
        name = entry["name"].strip()
        start_value = float(entry["start_value"])
        minimum = float(entry["minimum"])
        maximum = float(entry["maximum"])

        if not name:
            raise ValueError("Ein Parametername darf nicht leer sein.")

        if name in parameters:
            raise ValueError(f"Parameter doppelt vorhanden: {name}")

        if minimum > maximum:
            raise ValueError(
                f"Minimum ist größer als Maximum bei '{name}'."
            )

        if not minimum <= start_value <= maximum:
            raise ValueError(
                f"Startwert von '{name}' liegt außerhalb der Grenzen."
            )

        parameters[name] = ParameterDefinition(
            name=name,
            start_value=start_value,
            minimum=minimum,
            maximum=maximum,
        )

    objectives: dict[str, ObjectiveDefinition] = {}

    for entry in objective_entries:
        name = entry["name"].strip()
        direction = entry["direction"].strip().lower()
        function = entry.get("function", "placeholder").strip()

        if not name:
            raise ValueError("Eine Zielfunktion darf keinen leeren Namen haben.")

        if name in objectives:
            raise ValueError(f"Zielfunktion doppelt vorhanden: {name}")

        if direction not in {"minimize", "maximize"}:
            raise ValueError(
                f"Ungültige Richtung bei '{name}': {direction}"
            )

        objectives[name] = ObjectiveDefinition(
            name=name,
            direction=direction,
            function=function,
        )

    if not parameters:
        raise ValueError("Es wurde kein Parameter definiert.")

    if not objectives:
        raise ValueError("Es wurde keine Zielfunktion definiert.")

    return ConfigLibrary(
        parameters=MappingProxyType(parameters),
        objectives=MappingProxyType(objectives),
    )

def document_config_library(
    config_library: ConfigLibrary,
    manifest_path: str | Path,
) -> None:
    """Dokumentiert jeden importierten Parameter in einer Zeile."""

    manifest_path = Path(manifest_path)

    with manifest_path.open("r", encoding="utf-8") as manifest_file:
        manifest = json.load(manifest_file)

    placeholders: list[str] = []
    compact_entries: dict[str, dict] = {}

    for index, parameter in enumerate(
        config_library.parameters.values()
    ):
        placeholder = f"__PARAMETER_ENTRY_{index}__"
        placeholders.append(placeholder)

        compact_entries[placeholder] = {
            "name": parameter.name,
            "start_value/min/max": [
                parameter.start_value,
                parameter.minimum,
                parameter.maximum,
            ],
        }

    manifest["Importierte Parameter"] = placeholders

    formatted_json = json.dumps(
        manifest,
        indent=2,
        ensure_ascii=False,
    )

    for placeholder, parameter_entry in compact_entries.items():
        encoded_placeholder = json.dumps(
            placeholder,
            ensure_ascii=False,
        )

        encoded_entry = json.dumps(
            parameter_entry,
            ensure_ascii=False,
        )

        formatted_json = formatted_json.replace(
            encoded_placeholder,
            encoded_entry,
        )

    manifest_path.write_text(
        formatted_json + "\n",
        encoding="utf-8",
    )