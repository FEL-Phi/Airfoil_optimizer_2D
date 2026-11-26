"""
Export der Fluegelanordnung fuer das CAD.

Eine Datei, ein Format:

    anordnung.stp        alle Elemente als echte B-Spline-Kurven, zu
                         Flaechen geschlossen; mit Spannweite zusaetzlich
                         zu Koerpern ausgetragen        -> CAD (STEP AP214)

Frueher lagen hier noch IGES, DXF, je Element eine CSV und eine .dat sowie
eine Konfigurationsdatei daneben. Gebraucht wurde davon nichts: Im Team
laeuft SolidWorks, und SolidWorks nimmt die STEP. Ein Ordner voller
Dateien, von denen niemand weiss, welche die richtige ist, ist kein
Mehrwert, sondern eine Fehlerquelle - besonders fuer den naechsten
Jahrgang, der das hier uebernimmt.

Was der Flaechenvernetzer oder das Makro braucht, kommt nicht von hier,
sondern aus solidworks.py: die Punktdateien und die Uebersicht, also genau
die Dateien, gegen die der Abgleich spaeter nachmisst.

Koordinaten wie im ganzen Programm: x nach hinten in Anstroemrichtung, y
nach oben, z quer zur Fahrtrichtung (Spannweite). Einheit durchgehend
Millimeter, in der Datei ausdruecklich vermerkt - eine Geometrie ohne
Einheit ist die haeufigste Fehlerquelle beim Import.
"""

from __future__ import annotations

import dataclasses

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import geometry, wing

# Ab dieser Dicke gilt die Hinterkante als stumpf und bekommt eine eigene
# Kante. Darunter laufen Ober- und Unterseite zu einem Punkt zusammen.
BLUNT_TE_MM = 0.05


# ----------------------------------------------------------------------
# Geometrie aufbereiten
# ----------------------------------------------------------------------


@dataclass
class ElementCurves:
    """Die Kurven eines Elements, fertig fuer den Export.

    contour  Der Linienzug von der Hinterkante oben um die Nase herum bis zur
             Hinterkante unten. Bewusst NICHT geschlossen: Dadurch bleibt die
             Kante an der Hinterkante eine Kante und wird nicht rundgelutscht.
    te_edge  Die gerade Hinterkante, falls sie stumpf ist.
    """

    index: int
    name: str
    contour: np.ndarray            # (N, 2)
    te_edge: np.ndarray | None     # (2, 2) oder None
    chord_mm: float
    angle_deg: float
    leading_edge: np.ndarray
    trailing_edge: np.ndarray
    te_thickness_mm: float


def element_curves(item: wing.PlacedElement, points_per_side: int | None = None) -> ElementCurves:
    """Bereitet ein platziertes Element fuer den Export auf.

    Die stumpfe Hinterkante bleibt hier erhalten - anders als bei der
    Stroemungsrechnung, die sie schliesst. Fuer die Fertigung ist sie eine
    Vorgabe (Parameter 13), fuer das CAD also Pflicht.
    """
    foil = item.profile
    x, y_upper, y_lower = foil.x, foil.y_upper, foil.y_lower

    if points_per_side is not None and points_per_side + 1 < len(x):
        x_new = geometry.cosine_spacing(int(points_per_side) + 1)
        y_upper = np.interp(x_new, x, y_upper)
        y_lower = np.interp(x_new, x, y_lower)
        x = x_new

    e = item.element
    chord_vector = item.trailing_edge - item.leading_edge
    chord = float(np.linalg.norm(chord_vector))
    turn = float(np.degrees(np.arctan2(chord_vector[1], chord_vector[0])))

    upper = np.column_stack([x, y_upper]) * chord
    lower = np.column_stack([x, y_lower]) * chord
    # Hinterkante oben -> Nase -> Hinterkante unten, der Nasenpunkt nur einmal.
    contour = np.vstack([upper[::-1], lower[1:]])
    contour = geometry.rotate(contour, turn) + item.leading_edge

    te_mm = float(foil.te_thickness) * chord
    te_edge = None
    if te_mm > BLUNT_TE_MM:
        te_edge = np.vstack([contour[-1], contour[0]])

    return ElementCurves(
        index=item.index, name=e.name, contour=contour, te_edge=te_edge,
        chord_mm=float(e.chord_mm), angle_deg=float(e.angle_deg),
        leading_edge=np.array(item.leading_edge, dtype=float),
        trailing_edge=np.array(item.trailing_edge, dtype=float),
        te_thickness_mm=te_mm,
    )

# ----------------------------------------------------------------------
# STEP
# ----------------------------------------------------------------------


def write_step(curves: list[ElementCurves], path: str | Path,
               span_mm: float = 0.0) -> Path:
    """Schreibt alle Elemente als STEP AP214 in Millimetern.

    Ohne Spannweite ebene Flaechen, mit Spannweite ausgetragene Koerper.

    Frueher standen hier bei Spannweite null nur die nackten Kurven -
    formal eine gueltige STEP, praktisch unbrauchbar. SolidWorks meldete
    "Die Datei enthaelt keine Geometriedaten" und bot an, sie als reine
    Grafik zu importieren; herauskam nichts. Eine Kurvenmenge ist eben
    keine Geometrie, an der ein CAD etwas festmachen kann.

    Gebaut wird deshalb ueber denselben CAD-Kern, mit dem die Dateien auch
    geprueft werden - siehe kern.py. Was dort herauskommt, laesst sich
    importieren.
    """
    from . import kern

    occ = kern._occ()
    formen = []
    for curve in curves:
        # contour laeuft schon von der Hinterkante um die Nase zur
        # Hinterkante - genau die Reihenfolge, die die Spline braucht.
        flaeche = kern.flaeche_aus_kontur(curve.contour,
                                          stumpfe_hinterkante=curve.te_edge is not None,
                                          occ=occ)
        formen.append(kern.koerper(flaeche, span_mm, occ) if span_mm > 0.0
                      else flaeche)
    return kern.schreibe_step(formen, path, occ)


# ----------------------------------------------------------------------
# Gesamtexport
# ----------------------------------------------------------------------


def nase_in_den_ursprung(curves: list[ElementCurves], main_index: int = 0) -> list[ElementCurves]:
    """Schiebt die Anordnung so, dass der vorderste Punkt des Hauptelements
    im Ursprung (0, 0, 0) liegt - wie in der STEP fuer die Simulation
    (kern.nase_in_den_ursprung). Vorgabe Marco, 11.11.2026: jeder Fluegel hat
    denselben Bezugspunkt, fuers Parametrisieren und fuers CAD des Autos.
    """
    if not curves:
        return curves
    haupt = next((c for c in curves if c.index == main_index), curves[0])
    schub = -haupt.contour[int(np.argmin(haupt.contour[:, 0]))]
    return [dataclasses.replace(
        c, contour=c.contour + schub,
        te_edge=None if c.te_edge is None else c.te_edge + schub,
        leading_edge=c.leading_edge + schub,
        trailing_edge=c.trailing_edge + schub) for c in curves]


def export_all(placed: list[wing.PlacedElement], space: wing.BuildSpace | None = None,
               folder: str | Path = ".", inverted: bool = True, main_index: int = 0,
               span_mm: float = 0.0, result=None,
               points_per_side: int | None = None) -> list[Path]:
    """Schreibt die STEP der Anordnung und liefert den Pfad zurueck.

    Die uebrigen Angaben - Bauraum, Richtung, Hauptelement, Stroemung -
    aendern an der Datei nichts. Sie bleiben in der Liste, damit die
    Aufrufer im Programm unveraendert weiterlaufen.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    curves = [element_curves(item, points_per_side) for item in placed]
    curves = nase_in_den_ursprung(curves, main_index)

    # Fehlt der CAD-Kern, waere ein Absturz die falsche Antwort: Der Rest
    # des Programms laeuft ohne ihn weiter, und wer den Ordner spaeter
    # aufmacht, soll darin lesen koennen, was fehlt und wie er es holt.
    try:
        return [write_step(curves, folder / "anordnung.stp", span_mm=span_mm)]
    except Exception as fehler:
        if type(fehler).__name__ != "KernFehler":
            raise
        hinweis = folder / "ANORDNUNG_STP_FEHLT.txt"
        hinweis.write_text(
            "Die STEP-Datei konnte nicht geschrieben werden.\n\n"
            f"{fehler}\n", encoding="utf-8")
        return [hinweis]
