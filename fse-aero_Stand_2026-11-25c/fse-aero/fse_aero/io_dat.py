"""
Einlesen und Schreiben von Profil-Koordinatendateien (.dat).

Die UIUC-Datenbank enthaelt zwei verschiedene Dateiformate, die hier beide
erkannt und in eine einheitliche Reihenfolge gebracht werden:

  Selig-Format:    Eine durchgehende Punktfolge, beginnend an der Hinterkante,
                   ueber die Oberseite zur Nase, ueber die Unterseite zurueck
                   zur Hinterkante.

  Lednicer-Format: Zwei getrennte Punktfolgen (erst Oberseite, dann Unterseite),
                   jeweils von der Nase zur Hinterkante. Oft mit einer
                   Kopfzeile, die die Punktanzahl je Seite angibt (z.B. "61. 61.").

Nach dem Einlesen liegt jedes Profil intern immer in Selig-Reihenfolge vor.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Eine Zeile gilt als Koordinatenzeile, wenn sie genau zwei Zahlen enthaelt.
_NUM = re.compile(r"^\s*([-+]?\d*\.?\d+(?:[eEdD][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[eEdD][-+]?\d+)?)\s*$")


class AirfoilParseError(Exception):
    """Datei konnte nicht als Profil interpretiert werden."""


@dataclass
class RawAirfoil:
    """Ein rohes, noch nicht normalisiertes Profil."""

    name: str
    source_file: str
    coords: np.ndarray  # (N, 2) in Selig-Reihenfolge
    detected_format: str  # "selig" oder "lednicer"

    def __len__(self) -> int:
        return len(self.coords)


def _parse_number(token: str) -> float:
    # Manche alten Dateien nutzen Fortran-Exponenten (1.0D-3 statt 1.0E-3).
    return float(token.replace("D", "E").replace("d", "e"))


def _read_tokens(path: Path) -> tuple[str, list[tuple[float, float]], list[int]]:
    """Liest Name, Zahlenpaare und Positionen von Leerzeilen aus der Datei."""
    try:
        text = path.read_text(errors="replace")
    except OSError as exc:  # pragma: no cover - Dateisystemfehler
        raise AirfoilParseError(f"Datei nicht lesbar: {exc}") from exc

    name = ""
    pairs: list[tuple[float, float]] = []
    blank_after: list[int] = []  # Index in pairs, nach dem eine Leerzeile kam

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            if pairs:
                blank_after.append(len(pairs))
            continue
        match = _NUM.match(line)
        if match:
            try:
                pairs.append((_parse_number(match.group(1)), _parse_number(match.group(2))))
            except ValueError:
                continue
        elif not pairs and not name:
            # Erste nicht-numerische Zeile ist der Profilname.
            name = stripped

    if len(pairs) < 10:
        raise AirfoilParseError(f"Zu wenige Koordinatenpunkte gefunden ({len(pairs)})")

    return name, pairs, blank_after


def _strip_count_header(
    pairs: list[tuple[float, float]],
) -> tuple[list[tuple[float, float]], tuple[int, int] | None]:
    """Entfernt eine eventuelle Lednicer-Kopfzeile mit Punktanzahlen.

    Eine solche Zeile sieht aus wie "61.  61." - beide Werte deutlich groesser
    als 1 und damit keine gueltigen normierten Koordinaten.
    """
    first = pairs[0]
    if first[0] > 1.5 and first[1] > 1.5:
        counts = (int(round(first[0])), int(round(first[1])))
        return pairs[1:], counts
    return pairs, None


def _split_lednicer(
    xy: np.ndarray, counts: tuple[int, int] | None, blank_after: list[int]
) -> tuple[np.ndarray, np.ndarray] | None:
    """Zerlegt Lednicer-Daten in Ober- und Unterseite (je Nase -> Hinterkante).

    Rueckgabe None, wenn die Daten nicht wie zwei getrennte Seiten aussehen.
    """
    x = xy[:, 0]
    n = len(xy)

    # 1. Bevorzugt die angegebene Punktanzahl verwenden.
    if counts is not None and counts[0] + counts[1] == n:
        return xy[: counts[0]], xy[counts[0] :]

    # 2. Sonst eine Leerzeile als Trenner verwenden.
    for idx in blank_after:
        if 3 < idx < n - 3:
            return xy[:idx], xy[idx:]

    # 3. Sonst die Stelle suchen, an der x wieder auf die Nase zurueckspringt.
    #    (Ende der Oberseite bei x~1, Anfang der Unterseite bei x~0.)
    drops = np.where(np.diff(x) < -0.3)[0]
    if len(drops) == 1:
        split = int(drops[0]) + 1
        if 3 < split < n - 3:
            return xy[:split], xy[split:]

    return None


def read_dat(path: str | Path) -> RawAirfoil:
    """Liest eine .dat-Datei und liefert das Profil in Selig-Reihenfolge."""
    path = Path(path)
    name, pairs, blank_after = _read_tokens(path)
    pairs, counts = _strip_count_header(pairs)

    if len(pairs) < 10:
        raise AirfoilParseError("Zu wenige Koordinatenpunkte nach Kopfzeile")

    xy = np.asarray(pairs, dtype=float)
    if not np.all(np.isfinite(xy)):
        raise AirfoilParseError("Datei enthaelt ungueltige Zahlenwerte")

    x = xy[:, 0]

    # Selig: Start und Ende an der Hinterkante, Nase irgendwo dazwischen.
    looks_selig = x[0] > 0.5 and x[-1] > 0.5 and x.min() < 0.25

    if looks_selig and counts is None:
        return RawAirfoil(
            name=name or path.stem,
            source_file=str(path),
            coords=xy,
            detected_format="selig",
        )

    split = _split_lednicer(xy, counts, blank_after)
    if split is not None:
        first, second = split
        # Konvention: erst Oberseite, dann Unterseite - zur Sicherheit pruefen.
        if np.mean(first[:, 1]) < np.mean(second[:, 1]):
            first, second = second, first
        # Zusammensetzen zu Selig: Oberseite rueckwaerts (HK -> Nase),
        # dann Unterseite vorwaerts (Nase -> HK).
        coords = np.vstack([first[::-1], second])
        return RawAirfoil(
            name=name or path.stem,
            source_file=str(path),
            coords=coords,
            detected_format="lednicer",
        )

    if looks_selig:
        return RawAirfoil(
            name=name or path.stem,
            source_file=str(path),
            coords=xy,
            detected_format="selig",
        )

    raise AirfoilParseError(
        "Format nicht erkennbar (weder Selig- noch Lednicer-Reihenfolge)"
    )


def write_dat(path: str | Path, coords: np.ndarray, name: str = "airfoil") -> None:
    """Schreibt ein Profil im Selig-Format - lesbar fuer XFOIL, XFLR5 und CAD."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [name]
    lines += [f"{x:11.7f} {y:11.7f}" for x, y in coords]
    path.write_text("\n".join(lines) + "\n")
