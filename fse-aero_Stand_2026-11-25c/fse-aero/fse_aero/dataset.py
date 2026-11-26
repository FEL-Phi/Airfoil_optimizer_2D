"""
Aufbau des Datensatzes aus einem Ordner mit .dat-Dateien.

Liest alle Profile ein, bereitet sie auf, sortiert unbrauchbare aus und
speichert das Ergebnis als einzelne .npz-Datei. Diese Datei ist die Grundlage
fuer alle weiteren Schritte und muss nur einmal erzeugt werden.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import geometry
from .io_dat import AirfoilParseError, read_dat


@dataclass
class Dataset:
    """Alle aufbereiteten Profile als Matrix.

    Wichtig: In `vectors` stehen die Profile mit **geschlossener Hinterkante**.
    Die urspruengliche Hinterkantendicke jedes Profils steht getrennt in `te`.

    Grund: Die Hinterkantendicke soll ein eigener, unabhaengiger Parameter sein
    (Parameter 13). Bliebe sie in der Form enthalten, wuerde sie doppelt zaehlen -
    einmal in den gelernten Grundformen und einmal im Regler.
    """

    x: np.ndarray  # (n,) gemeinsame Stuetzstellen
    vectors: np.ndarray  # (N, 2n) Formvektoren mit geschlossener Hinterkante
    names: list[str]
    files: list[str]
    te: np.ndarray  # (N,) urspruengliche Hinterkantendicke je Profil

    def __len__(self) -> int:
        return len(self.vectors)

    @property
    def n_points(self) -> int:
        return len(self.x)

    def closed_airfoil(self, index: int) -> geometry.ProcessedAirfoil:
        """Die Trainingsform: Profil mit geschlossener Hinterkante."""
        return geometry.from_vector(self.vectors[index], self.x, self.names[index])

    def airfoil(self, index: int) -> geometry.ProcessedAirfoil:
        """Das vollstaendige Originalprofil einschliesslich seiner Hinterkantendicke."""
        return self.closed_airfoil(index).with_te_thickness(float(self.te[index]))

    def index_of(self, name: str) -> int:
        """Sucht ein Profil nach Namen (Gross-/Kleinschreibung egal)."""
        target = name.strip().lower()
        for i, (n, f) in enumerate(zip(self.names, self.files)):
            if n.strip().lower() == target or Path(f).stem.lower() == target:
                return i
        for i, (n, f) in enumerate(zip(self.names, self.files)):
            if target in n.strip().lower() or target in Path(f).stem.lower():
                return i
        raise KeyError(f"Profil '{name}' nicht im Datensatz gefunden")

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            x=self.x,
            vectors=self.vectors,
            names=np.array(self.names, dtype=object),
            files=np.array(self.files, dtype=object),
            te=self.te,
        )

    @classmethod
    def load(cls, path: str | Path) -> "Dataset":
        data = np.load(path, allow_pickle=True)
        vectors = data["vectors"]
        return cls(
            x=data["x"],
            vectors=vectors,
            names=list(data["names"]),
            files=list(data["files"]),
            # Aeltere Datensaetze kennen die Hinterkantendicke noch nicht.
            te=data["te"] if "te" in data.files else np.zeros(len(vectors)),
        )


@dataclass
class BuildReport:
    """Protokoll des Einlesevorgangs."""

    total_files: int
    accepted: int
    rejected: list[tuple[str, str]]  # (Dateiname, Grund)
    formats: dict[str, int]

    def summary(self) -> str:
        lines = [
            f"Dateien gefunden:      {self.total_files}",
            f"Profile uebernommen:   {self.accepted}",
            f"Aussortiert:           {len(self.rejected)}",
            "",
            "Erkannte Dateiformate:",
        ]
        for fmt, count in sorted(self.formats.items()):
            lines.append(f"  {fmt:12s} {count}")

        if self.rejected:
            reasons: dict[str, int] = {}
            for _, reason in self.rejected:
                key = reason.split("(")[0].strip()
                reasons[key] = reasons.get(key, 0) + 1
            lines.append("")
            lines.append("Gruende fuers Aussortieren:")
            for reason, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
                lines.append(f"  {count:4d}x  {reason}")
        return "\n".join(lines)


def build(
    raw_dir: str | Path,
    n_points: int = 100,
    min_thickness: float = 0.004,
    max_thickness: float = 0.45,
) -> tuple[Dataset, BuildReport]:
    """Liest alle .dat-Dateien eines Ordners ein und baut den Datensatz."""
    raw_dir = Path(raw_dir)
    files = sorted(raw_dir.glob("*.dat"))
    if not files:
        raise FileNotFoundError(f"Keine .dat-Dateien in {raw_dir} gefunden")

    vectors: list[np.ndarray] = []
    names: list[str] = []
    sources: list[str] = []
    te_values: list[float] = []
    rejected: list[tuple[str, str]] = []
    formats: dict[str, int] = {}
    x_common: np.ndarray | None = None

    for path in files:
        try:
            raw = read_dat(path)
            processed = geometry.process(
                raw.coords, name=raw.name, source_file=path.name, n_points=n_points
            )
            geometry.validate(
                processed,
                min_thickness=min_thickness,
                max_thickness=max_thickness,
            )
        except (AirfoilParseError, geometry.GeometryError) as exc:
            rejected.append((path.name, str(exc)))
            continue
        except Exception as exc:  # unerwartete Fehler nicht den Lauf abbrechen lassen
            rejected.append((path.name, f"Unerwarteter Fehler ({type(exc).__name__}): {exc}"))
            continue

        if x_common is None:
            x_common = processed.x
        # Hinterkantendicke abtrennen: Die Form wird geschlossen gespeichert,
        # die Dicke separat als eigener Parameter.
        te_values.append(processed.te_thickness)
        vectors.append(processed.with_te_thickness(0.0).vector)
        names.append(processed.name)
        sources.append(path.name)
        formats[raw.detected_format] = formats.get(raw.detected_format, 0) + 1

    if not vectors:
        raise RuntimeError("Kein einziges Profil konnte eingelesen werden")

    dataset = Dataset(
        x=x_common,
        vectors=np.asarray(vectors),
        names=names,
        files=sources,
        te=np.asarray(te_values, dtype=float),
    )
    report = BuildReport(
        total_files=len(files),
        accepted=len(vectors),
        rejected=rejected,
        formats=formats,
    )
    return dataset, report
