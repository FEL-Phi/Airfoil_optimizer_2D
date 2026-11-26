"""
Einlesen der Konfigurationsdatei.

Alle Einstellungen stehen in einer YAML-Datei (siehe config/default.yaml).
So laesst sich das Programm bedienen, ohne Programmcode zu aendern.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULTS: dict[str, Any] = {
    "pfade": {
        "rohdaten": "data/raw",
        "datensatz": "data/processed/dataset.npz",
        "modell": "data/processed/profil_dna.npz",
        "ausgabe": "outputs",
    },
    "aufbereitung": {
        "stuetzstellen": 100,
        "min_dicke": 0.004,
        "max_dicke": 0.45,
    },
    "parametrisierung": {
        "anzahl_parameter": 12,
        "grenzen_perzentil": 2.0,
        "hinterkante_max": 0.03,
    },
    "bauraum": {
        "tiefe_mm": 580.0,
        "bodenabstand_mm": 30.0,
        "oberkante_mm": 350.0,
    },
    "ansicht": {
        "anzahl_elemente": 3,
        "abtriebsrichtung": True,
    },
    "auswertung": {
        "vergleichsprofile": ["naca2412", "s1223", "e423", "naca63412"],
        "anzahl_erzeugte": 9,
        "zufallszahl": 0,
    },
}


@dataclass
class Config:
    """Konfiguration mit Zugriff ueber Punktpfade, z.B. cfg.get('pfade.modell')."""

    data: dict[str, Any] = field(default_factory=lambda: _deep_copy(DEFAULTS))
    root: Path = field(default_factory=Path.cwd)

    _FEHLT = object()

    def get(self, dotted_key: str, fallback: Any = _FEHLT) -> Any:
        """Eine Einstellung holen.

        Ohne fallback ist eine fehlende Einstellung ein Fehler - so faellt
        ein Tippfehler in der Konfiguration sofort auf. Mit fallback ist sie
        nur eine fehlende Einstellung: Eine Konfigurationsdatei aus einem
        frueheren Jahrgang kennt neuere Schluessel nicht und soll das
        Programm trotzdem starten lassen.
        """
        node: Any = self.data
        for part in dotted_key.split("."):
            if not isinstance(node, dict) or part not in node:
                if fallback is not Config._FEHLT:
                    return fallback
                raise KeyError(f"Einstellung '{dotted_key}' nicht gefunden")
            node = node[part]
        return node

    def path(self, dotted_key: str) -> Path:
        """Wie get, liefert aber einen absoluten Pfad relativ zum Projektordner."""
        value = Path(str(self.get(dotted_key)))
        return value if value.is_absolute() else (self.root / value)


def _deep_copy(source: dict[str, Any]) -> dict[str, Any]:
    return {k: (_deep_copy(v) if isinstance(v, dict) else v) for k, v in source.items()}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def load(path: str | Path | None = None, root: Path | None = None) -> Config:
    """Laedt die Konfiguration; fehlende Werte werden mit Standardwerten ergaenzt."""
    data = _deep_copy(DEFAULTS)
    if path is not None:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {path}")
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(loaded, dict):
            raise ValueError("Konfigurationsdatei muss ein YAML-Objekt enthalten")
        _deep_merge(data, loaded)
        root = root or path.resolve().parent.parent
    return Config(data=data, root=(root or Path.cwd()).resolve())
