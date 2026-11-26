"""
Mehrelement-Fluegel: mehrere Profile zu einer Anordnung zusammensetzen.

Ein Frontfluegel besteht aus mehreren hintereinander liegenden Profilen
(Hauptelement plus Flaps). Dieses Modul setzt sie zusammen, rechnet alles in
Millimeter um und prueft die Anordnung gegen den zulaessigen Bauraum.

Koordinatensystem (alles in Millimetern):
    x  zeigt entgegen der Fahrtrichtung, also nach hinten.
       x = 0 liegt an der Nase des ersten Elements.
    y  zeigt nach oben.
       y = 0 ist der Boden.

Anordnung der Elemente:
    Ausgangspunkt ist das Hauptelement. Nach hinten folgen Flaps, nach vorne
    koennen Slats sitzen. Jeder Nachbar wird ueber drei Groessen beschrieben:

        Anstellwinkel  Winkel des Elements gegen die Anstroemung.
        Overlap        Horizontale Ueberdeckung zum Nachbarn (positiv =
                       die Elemente schieben sich uebereinander).
        Slot Gap       Der Spalt zwischen beiden - der Kanal, durch den Luft
                       von der Druck- auf die Saugseite stroemt und dort die
                       Grenzschicht auffrischt. Genau deshalb vertraegt ein
                       Mehrelementfluegel viel staerkere Umlenkung.

    Der Spalt wird vorgegeben, nicht der Hoehenversatz: Er ist die wirksame
    Groesse, der Versatz ergibt sich daraus und wird nur angezeigt.

    Ein Slat ist ein kleines Element VOR dem Hauptelement. Sein Spalt an der
    Nase erlaubt dem Hauptelement einen deutlich groesseren Anstellwinkel,
    bevor die Stroemung abreisst.

    x = 0 liegt immer an der Nase des vordersten Elements.

Abtriebsrichtung:
    Ein Frontfluegel erzeugt Abtrieb, steht also gegenueber der ueblichen
    Darstellung auf dem Kopf. Mit `inverted=True` wird die Profilform an der
    Sehnenlinie gespiegelt - aus Auftrieb wird Abtrieb.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import geometry
from .parametrization import ProfileDNA


@dataclass
class Element:
    """Ein einzelnes Fluegelelement."""

    # Form: 12 gelernte Parameter + Hinterkantendicke (siehe parametrization.py)
    parameters: np.ndarray
    chord_mm: float = 300.0
    angle_deg: float = 0.0
    # Nur fuer Element 1 ausgewertet:
    height_mm: float = 350.0
    # Nur fuer Nachbarn des Hauptelements ausgewertet:
    overlap_mm: float = 20.0
    # Gewuenschter Spalt zum Nachbarn. Die Lage wird dafuer gesucht - der Spalt
    # ist die stroemungsmechanisch bedeutsame Groesse, der Hoehenversatz nur
    # ein Hilfsmass, das sich daraus ergibt.
    gap_mm: float = 8.0
    # Auf welcher Seite des Nachbarn das Element sitzt: "oben", "unten", "auto".
    # Ein und derselbe Spalt ist naemlich zweimal erfuellbar - das Element kann
    # ueber ODER unter dem Nachbarn liegen.
    #
    # Vorgabe ist "auto" (seit 13.11.2026, vorher "oben"): die Seite, auf der
    # der Spalt wirkt. Ein Flap sitzt mit seiner Nase auf der DRUCKSEITE der
    # Hinterkante seines Vorgaengers - nur dann stroemt Luft von der
    # Druckseite durch den Spalt auf die Saugseite des Flaps und haelt dort
    # die Grenzschicht an. Beim Abtriebsfluegel liegt die Druckseite oben,
    # der Flap also ueber der Hinterkante. Ein Slat sitzt umgekehrt mit seiner
    # Hinterkante auf der SAUGSEITE der Nase des Hauptelements (Abtrieb:
    # darunter). "oben"/"unten" erzwingen eine Seite fuer dieses Element.
    side: str = "auto"
    name: str = "Element"
    # V12 Kantenradien nach T 2.4.1 (23.11.2026), gesetzt von
    # optimize.Erbgut.zu_elementen, 0 = aus: Nasenradius des vordersten
    # Elements und Mindestdicke der (dann runden) Hinterkante des letzten.
    nase_min_mm: float = 0.0
    hinterkante_min_mm: float = 0.0

    # Wird beim Zusammenbau gesetzt und ist nur zur Anzeige gedacht.
    stagger_mm: float = 0.0

    def copy(self) -> "Element":
        return replace(self, parameters=np.array(self.parameters, dtype=float))


@dataclass
class BuildSpace:
    """Zulaessiger Bauraum als Rechteck.

    depth_mm       groesste Laenge der ganzen Anordnung.
    floor_mm       Hoehe des tiefsten Punkts ueber der Strasse.
    height_mm      wie hoch der Fluegel ab floor_mm noch werden darf
                   (Oberkante des Bauraums minus floor_mm).

    Vorgabe November 2026: hoechstens 580 mm lang (625 laut Regelwerk, 45 mm
    fuer Endplatte, 3D-Form und Toleranz; T 2.1.3 gilt nur geradeaus; 2D gilt
    fuer den Mittelteil zwischen den Reifen), tiefster Punkt mindestens
    30 mm und hoechster Punkt hoechstens 350 mm ueber der Strasse. Der
    Kasten hier ist relativ zum Fluegel gedacht: Wo genau er ueber der
    Strasse sitzt, legt der Bodenabstand der Simulation fest.
    """

    depth_mm: float = 580.0
    floor_mm: float = 30.0
    height_mm: float = 320.0

    @property
    def ceiling_mm(self) -> float:
        return self.floor_mm + self.height_mm


@dataclass
class PlacedElement:
    """Ein fertig platziertes Element mit seiner Kontur in Millimetern."""

    index: int
    element: Element
    contour: np.ndarray  # (N, 2) geschlossener Umriss
    camber: np.ndarray  # (M, 2) Skelettlinie
    leading_edge: np.ndarray  # (2,)
    trailing_edge: np.ndarray  # (2,)
    profile: geometry.ProcessedAirfoil = field(repr=False, default=None)


# ----------------------------------------------------------------------
# Aufbau
# ----------------------------------------------------------------------


def _shape(dna: ProfileDNA, element: Element, inverted: bool) -> geometry.ProcessedAirfoil:
    """Profilform aus den Parametern, bei Bedarf fuer Abtrieb gespiegelt.

    V12: nase_min_mm / hinterkante_min_mm des Elements werden hier
    eingehalten (Nase aufdicken, Hinterkante mindestens so dick)."""
    foil = dna.profile(element.parameters, name=element.name)
    sehne = max(float(element.chord_mm), 1e-9)
    te_min = float(getattr(element, "hinterkante_min_mm", 0.0) or 0.0)
    if te_min > 0.0 and float(foil.y_upper[-1] - foil.y_lower[-1]) * sehne < te_min - 1e-9:
        foil = foil.with_te_thickness(te_min / sehne)
    nase_min = float(getattr(element, "nase_min_mm", 0.0) or 0.0)
    if nase_min > 0.0:
        foil = geometry.nase_mindestradius(foil, nase_min / sehne)
    if not inverted:
        return foil
    # Spiegeln an der Sehnenlinie: Ober- und Unterseite tauschen die Rollen.
    return geometry.ProcessedAirfoil(
        name=foil.name,
        source_file=foil.source_file,
        x=foil.x,
        y_upper=-foil.y_lower,
        y_lower=-foil.y_upper,
    )


def _turn(angle_deg: float, inverted: bool) -> float:
    """Drehrichtung passend zur Wirkrichtung des Fluegels.

    Ein positiver Anstellwinkel soll immer "mehr Wirkung" bedeuten. Beim
    normalen Auftriebsfluegel heisst das Nase hoch (Drehung um -angle), beim
    umgedrehten Abtriebsfluegel genau andersherum. Ohne diese Unterscheidung
    kaskadiert ein Frontfluegel mit steigenden Flapwinkeln in den Boden.
    """
    return angle_deg if inverted else -angle_deg


def _prefer_upper(element: Element, default: bool) -> bool:
    """Soll das Element ueber dem Nachbarn gesucht werden?

    Vorgabe des Konstrukteurs schlaegt die Voreinstellung; "auto" nimmt die
    Seite, auf der der Spalt wirkt (siehe Element.side).
    """
    side = getattr(element, "side", "auto")
    if side == "oben":
        return True
    if side == "unten":
        return False
    return default


def _place(foil: geometry.ProcessedAirfoil, chord_mm: float, turn_deg: float,
           leading_edge: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Skaliert auf Millimeter, dreht um die Nase und schiebt an ihren Platz."""
    upper = np.column_stack([foil.x, foil.y_upper]) * chord_mm
    lower = np.column_stack([foil.x, foil.y_lower]) * chord_mm
    camber = np.column_stack([foil.x, foil.camber]) * chord_mm

    contour = np.vstack([upper, lower[::-1], upper[:1]])
    contour = geometry.rotate(contour, turn_deg) + leading_edge
    camber = geometry.rotate(camber, turn_deg) + leading_edge
    return contour, camber


def _direction(turn_deg: float) -> np.ndarray:
    """Einheitsvektor von der Nase zur Hinterkante."""
    rad = np.radians(turn_deg)
    return np.array([np.cos(rad), np.sin(rad)])


def _build_one(dna: ProfileDNA, element: Element, inverted: bool,
               leading_edge: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Kontur, Skelettlinie und Hinterkante fuer eine gegebene Nasenlage."""
    foil = _shape(dna, element, inverted)
    turn = _turn(element.angle_deg, inverted)
    contour, camber = _place(foil, element.chord_mm, turn, leading_edge)
    trailing_edge = leading_edge + element.chord_mm * _direction(turn)
    return contour, camber, trailing_edge


def _min_distance(a: np.ndarray, b: np.ndarray, step: int = 1) -> float:
    """Kleinster Abstand zweier Punktwolken; step > 1 tastet gröber ab."""
    a, b = a[::step], b[::step]
    return float(np.min(np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)))


def _solve_stagger(base_contour: np.ndarray, neighbour: np.ndarray,
                   target_gap: float, span: float, prefer_upper: bool) -> float:
    """Sucht den Hoehenversatz, der den gewuenschten Spalt ergibt.

    Der Versatz verschiebt das Element nur - die Form aendert sich nicht.
    Deshalb wird die Kontur einmal fertig gebaut (base_contour, Versatz null)
    und danach lediglich verschoben; das ist um ein Vielfaches schneller, als
    sie in jedem Suchschritt neu aus den Parametern zu erzeugen.

    Zwei Feinheiten stecken darin:

    Erstens ist der Spalt nicht eindeutig - ein Element kann ueber ODER unter
    dem Nachbarn liegen und dabei denselben Abstand haben. Welche Seite richtig
    ist, haengt von der Wirkrichtung ab: Beim Abtriebsfluegel liegt die
    Druckseite oben, ein Flap gehoert also nach oben (Nase ueber der
    Hinterkante des Vorgaengers), ein Slat nach unten. Bis 13.11.2026 stand
    das hier verkehrt herum - Flaps landeten auf der Saugseite, wo der Spalt
    Luft von unten nach oben drueckt statt umgekehrt.

    Zweitens wird waehrend der Suche grob abgetastet, sonst waere die
    Live-Ansicht traege. Grobe Abtastung ueberschaetzt den Abstand aber, weil
    die engste Stelle zwischen den Stuetzpunkten liegen kann - deshalb zum
    Schluss ein paar Schritte mit der vollen Kontur.
    """
    def gap_for(stagger: float, step: int) -> float:
        shifted = base_contour + np.array([0.0, stagger])
        return _min_distance(shifted, neighbour, step=step)

    grid = np.linspace(-0.9 * span, 1.8 * span, 30)
    if prefer_upper:
        grid = grid[::-1]

    values = [gap_for(v, 4) for v in grid]
    bracket = None
    for i in range(len(grid) - 1):
        if (values[i] - target_gap) * (values[i + 1] - target_gap) <= 0:
            bracket = (float(grid[i]), float(grid[i + 1]))
            break
    if bracket is None:
        return float(grid[int(np.argmin([abs(v - target_gap) for v in values]))])

    low, high = bracket
    low_value = gap_for(low, 4) - target_gap
    for _ in range(16):
        mid = 0.5 * (low + high)
        mid_value = gap_for(mid, 4) - target_gap
        if low_value * mid_value <= 0:
            high = mid
        else:
            low, low_value = mid, mid_value

    # Feinschliff mit der vollen Kontur: Sekantenschritte auf den Zielspalt.
    previous = 0.5 * (low + high)
    previous_error = gap_for(previous, 1) - target_gap
    current = previous + 0.02 * span
    for _ in range(4):
        error = gap_for(current, 1) - target_gap
        if abs(error) < 0.02:
            break
        slope = error - previous_error
        if abs(slope) < 1e-9:
            break
        step = error * (current - previous) / slope
        previous, previous_error = current, error
        current = current - float(np.clip(step, -0.4 * span, 0.4 * span))
    return float(current)


def assemble(dna: ProfileDNA, elements: list[Element], inverted: bool = True,
             main_index: int = 0) -> list[PlacedElement]:
    """Setzt die Elemente zu einer Anordnung zusammen.

    Ausgehend vom Hauptelement wird nach hinten (Flaps) und nach vorne (Slats)
    gekettet. Anschliessend wird alles so verschoben, dass die Nase des
    vordersten Elements bei x = 0 liegt.
    """
    if not elements:
        return []
    main_index = max(0, min(int(main_index), len(elements) - 1))
    built: dict[int, dict] = {}

    main = elements[main_index]
    leading = np.array([0.0, float(main.height_mm)])
    contour, camber, trailing = _build_one(dna, main, inverted, leading)
    built[main_index] = {"contour": contour, "camber": camber,
                         "le": leading, "te": trailing, "stagger": 0.0}

    # Nach hinten: Flaps haengen an der Hinterkante des Vorgaengers.
    for i in range(main_index + 1, len(elements)):
        element, previous = elements[i], built[i - 1]
        anchor = previous["te"] + np.array([-float(element.overlap_mm), 0.0])
        base, _, _ = _build_one(dna, element, inverted, anchor)
        # Flap: Nase auf der Druckseite des Vorgaengers (Abtrieb: oben).
        stagger = _solve_stagger(base, previous["contour"], float(element.gap_mm),
                                 max(element.chord_mm, 60.0),
                                 prefer_upper=_prefer_upper(element, inverted))
        leading = anchor + np.array([0.0, stagger])
        contour, camber, trailing = _build_one(dna, element, inverted, leading)
        built[i] = {"contour": contour, "camber": camber,
                    "le": leading, "te": trailing, "stagger": stagger}

    # Nach vorne: Slats haengen mit ihrer Hinterkante an der Nase des Nachfolgers.
    for i in range(main_index - 1, -1, -1):
        element, following = elements[i], built[i + 1]
        turn = _turn(element.angle_deg, inverted)
        anchor = following["le"] + np.array([float(element.overlap_mm), 0.0])
        base_le = anchor - element.chord_mm * _direction(turn)
        base, _, _ = _build_one(dna, element, inverted, base_le)
        # Slat: Hinterkante auf der Saugseite der Nase (Abtrieb: unten).
        stagger = _solve_stagger(base, following["contour"], float(element.gap_mm),
                                 max(element.chord_mm, 60.0),
                                 prefer_upper=_prefer_upper(element, not inverted))
        trailing = anchor + np.array([0.0, stagger])
        leading = base_le + np.array([0.0, stagger])
        contour, camber, _ = _build_one(dna, element, inverted, leading)
        built[i] = {"contour": contour, "camber": camber,
                    "le": leading, "te": trailing, "stagger": stagger}

    # Nase des vordersten Elements auf x = 0 schieben.
    shift = np.array([-min(float(b["le"][0]) for b in built.values()), 0.0])

    placed: list[PlacedElement] = []
    for i, element in enumerate(elements):
        data = built[i]
        element.stagger_mm = float(data["stagger"])
        placed.append(PlacedElement(
            index=i,
            element=element,
            contour=data["contour"] + shift,
            camber=data["camber"] + shift,
            leading_edge=data["le"] + shift,
            trailing_edge=data["te"] + shift,
            profile=_shape(dna, element, inverted),
        ))
    return placed


def drehen(placed: list[PlacedElement], winkel_grad: float, inverted: bool = True,
           main_index: int = 0) -> list[PlacedElement]:
    """Den ganzen Fluegel starr um die Nase des Hauptelements drehen.

    Fuer den Anstellwinkel-Sweep (Phi, 13.11.2026): Eine Variante wird bei
    mehreren Anstellwinkeln gerechnet, jede davon heisst Konfiguration.
    Alle Elemente drehen gemeinsam - Spalte und Overlaps bleiben exakt, wie
    sie sind.

    winkel_grad wie Element.angle_deg: positiv heisst "mehr Wirkung", beim
    Abtriebsfluegel also Nase nach unten. Jedes Element bekommt den Winkel
    auf seinen eigenen Anstellwinkel aufgeschlagen, damit Uebersicht und CAD
    die gedrehte Lage beschreiben.

    Drehpunkt ist immer die Leading Edge des Hauptelements (Phi). Wird der
    Fluegel danach wieder mit dem tiefsten Punkt auf den Bodenabstand
    gesetzt, waere ein anderer Drehpunkt ohnehin nur eine Verschiebung.

    Zum Schluss liegt die vorderste Nase wieder bei x = 0, wie nach
    assemble().
    """
    if not placed:
        return []
    main_index = max(0, min(int(main_index), len(placed) - 1))
    haupt = placed[main_index]
    punkt = np.asarray(haupt.leading_edge, dtype=float)
    drehung = _turn(float(winkel_grad), inverted)

    def d(p):
        return geometry.rotate(np.asarray(p, dtype=float), drehung, origin=tuple(punkt))

    gedreht: list[PlacedElement] = []
    for item in placed:
        element = item.element.copy()
        element.angle_deg = float(element.angle_deg) + float(winkel_grad)
        gedreht.append(PlacedElement(
            index=item.index, element=element, contour=d(item.contour),
            camber=d(item.camber), leading_edge=d(item.leading_edge),
            trailing_edge=d(item.trailing_edge), profile=item.profile))
    verschiebung = np.array([-min(float(g.leading_edge[0]) for g in gedreht), 0.0])
    for g in gedreht:
        g.contour = g.contour + verschiebung
        g.camber = g.camber + verschiebung
        g.leading_edge = g.leading_edge + verschiebung
        g.trailing_edge = g.trailing_edge + verschiebung
    return gedreht


# ----------------------------------------------------------------------
# Auswertung der Anordnung
# ----------------------------------------------------------------------


# Unter diesem Spalt wird es fertigungstechnisch und stroemungsmechanisch
# unbrauchbar - zwei CFK-Schalen so dicht nebeneinander sind nicht baubar.
MIN_SLOT_MM = 3.0

# Kleinste Sehne eines Elements. Ein Flap mit 25 mm Sehne (DD-Lauf v2,
# INITIAL_0007: 17 % von 145 mm) liess sich in Star-CCM+ nicht vernetzen
# ("Auto source mesher does not support vertex-connected source surfaces").
# Unter 40 mm ist ein Element aus CFK ohnehin kaum sinnvoll zu fertigen
# (19.11.2026). Angehoben auf 60 mm (19.11.2026 nachts, Marco): bei 40 mm
# und 16 m/s liegt Re nur bei etwa 4e4 - dort spielen laminare
# Abloeseblasen mit, die das voll-turbulente RANS-Modell nicht abbildet.
# 60 mm -> Re etwa 6e4.
MIN_SEHNE_MM = 60.0

# Ein Schlitz muss sich VERENGEN - vom Eintritt (an der Nase des hinteren
# Elements) zum Austritt (an der Hinterkante des vorderen). Nur dann wird die
# Luft darin beschleunigt und frischt die Grenzschicht auf dem hinteren Element
# auf. Fachbuch (McBeath, Competition Car Aerodynamics, S. 102): "the most
# critical criterion". Verlangt wird: Eintritt mindestens 10 % weiter als der
# Austritt. Ohne Overlap (Nase hinter der Kante) gibt es keinen Kanal; beide
# Breiten sind dann gleich, das Verhaeltnis liegt bei 1,0 (G03-K03: 0,95 / 0,99).
MIN_VERENGUNG = 1.1

# Gurney-Flap (V8, Entscheidung Marco 23.11.2026): eine schmale Leiste an der
# Hinterkante des letzten Elements, senkrecht zur Sehne, auf der Druckseite
# (beim Abtriebsfluegel oben). Literatur: 1,5 % Sehne bringen etwa +0,3 c_l
# (Jang 1992, Kap. 7 [73]); ueber 1,5-2 % sinkt die Gleitzahl (Storms & Ross
# 1995 [43]). Gebaut wird er erst ab GURNEY_MIN_PROZENT der Sehne UND ab
# GURNEY_MIN_MM - darunter ist er weder fertigbar noch sauber zu vernetzen
# und gilt als "aus". So kann der GA ihn ueber das Gen auch abschalten.
GURNEY_MIN_PROZENT = 0.3
GURNEY_MIN_MM = 1.0
# Dicke der Leiste in Stroemungsrichtung (Winkelleiste, wie in der Literatur
# duenn; die Kantenradien nach T 2.4.1 kommen mit V12).
GURNEY_DICKE_MM = 1.0
# So weit taucht die Unterkante der Leiste ins Profil ein, damit Profil und
# Leiste sicher zu EINER Flaeche verschmelzen (nicht am Hinterkantenpunkt).
GURNEY_EINTAUCHEN_MM = 0.05

# V12 Kantenradien nach T 2.4.1 (Entscheidung Marco 23.11.2026). Gilt fuer
# Kanten, die ein stehender Fussgaenger beruehren kann: die Nase des
# vordersten Elements (nach vorn gerichtet: >= 3 mm), die Hinterkante des
# letzten Elements und die freie Kante des Gurney (>= 1 mm, also mindestens
# 2 mm dick und halbrund). Verdeckte Kanten (Flap-Nasen im Schlitz,
# Hinterkante unter dem Overlap) bleiben, wie sie sind - unsere Auslegung,
# offene Frage 8 in der Regelwerk-Notiz.
NASE_MIN_RADIUS_MM = 3.0
HINTERKANTE_RUND_MIN_MM = 2.0
GURNEY_DICKE_RUND_MM = 2.0


def gurney_hoehe_mm(prozent: float, sehne_mm: float) -> float:
    """Hoehe der Leiste in mm - 0, wenn sie nach den Grenzen oben "aus" ist."""
    h = float(prozent) / 100.0 * float(sehne_mm)
    if float(prozent) < GURNEY_MIN_PROZENT - 1e-12 or h < GURNEY_MIN_MM - 1e-12:
        return 0.0
    return h


def _halbkreis(a: np.ndarray, b: np.ndarray, aussen: np.ndarray, anzahl: int = 13) -> np.ndarray:
    """Punkte eines Halbkreises von a nach b (ohne a und b), nach aussen gewoelbt."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    m, r = 0.5 * (a + b), 0.5 * float(np.linalg.norm(b - a))
    u = (a - m) / max(r, 1e-12)
    v = np.asarray(aussen, dtype=float)
    v = v - (v @ u) * u
    v = v / max(float(np.linalg.norm(v)), 1e-12)
    t = np.linspace(0.0, np.pi, anzahl)[1:-1]
    return m + r * (np.outer(np.cos(t), u) + np.outer(np.sin(t), v))


def kappe_punkte(kontur: np.ndarray, je_seite: int, scharf: bool) -> np.ndarray | None:
    """V12: Umriss der runden Kappe an einer stumpfen Hinterkante (mm).

    Halbkreis ueber die Hinterkante (Durchmesser = Hinterkantendicke), nach
    hinten gewoelbt - genau so baut kern.flaeche_aus_kontur sie. Als
    geschlossener Linienzug Hinterkante-Bogen-Hinterkante; None bei scharfer
    Hinterkante. Fuer den Abgleich (Bereich ausnehmen)."""
    if scharf:
        return None
    k = np.asarray(kontur, dtype=float)
    m = int(je_seite)
    a, b = k[m - 1], k[m]
    mitte = 0.5 * (a + b)
    nase = k[int(np.argmax(np.linalg.norm(k - mitte, axis=1)))]
    bogen = _halbkreis(a, b, mitte - nase, anzahl=25)
    return np.vstack([[a], bogen, [b]])


def gurney_punkte(kontur: np.ndarray, je_seite: int, scharf: bool, hoehe_mm: float,
                  dicke_mm: float = GURNEY_DICKE_MM, nach_oben: bool = True,
                  spitze_rund: bool = False) -> np.ndarray:
    """Umriss der Gurney-Leiste als geschlossener Linienzug (mm).

    kontur in Dateireihenfolge (Nase zuerst, erste Seite bis zur Hinterkante,
    zweite Seite zurueck), schon skaliert, gedreht und versetzt - so wie
    kern.konturen_aus_ordner und abgleich.sollkonturen sie aufstellen.
    Die Leiste sitzt an der Hinterkante auf der Seite, deren Normale nach
    oben (nach_oben=True, Abtrieb) bzw. unten zeigt; ihre Rueckseite liegt
    buendig mit der Hinterkante, ihre Unterkante folgt der Profiloberflaeche
    auf dicke_mm Laenge.

    spitze_rund (V12, T 2.4.1): die freie Kante als Halbkreis mit dem Radius
    dicke_mm/2 - die Leiste bleibt insgesamt hoehe_mm hoch.
    """
    k = np.asarray(kontur, dtype=float)
    m = int(je_seite)
    te = [m - 1] if scharf else [m - 1, m]
    te_mitte = k[te].mean(axis=0)
    le = k[int(np.argmax(np.linalg.norm(k - te_mitte, axis=1)))]
    c = te_mitte - le
    c = c / max(float(np.linalg.norm(c)), 1e-12)
    n = np.array([-c[1], c[0]])
    if (n[1] < 0.0) == bool(nach_oben):
        n = -n
    # Hinterkantenpunkt der Druckseite und Laufrichtung zur Nase
    if scharf:
        p_i = m - 1
        nach_vorn = -1 if (k[m - 2] - k[m - 1]) @ n > (k[m % len(k)] - k[m - 1]) @ n else 1
    elif (k[m - 1] - te_mitte) @ n >= (k[m] - te_mitte) @ n:
        p_i, nach_vorn = m - 1, -1
    else:
        p_i, nach_vorn = m, 1
    p = k[p_i]
    boden = [p]
    i = p_i
    while 0 <= i + nach_vorn < len(k):
        i += nach_vorn
        boden.append(k[i])
        if (p - k[i]) @ c >= dicke_mm:
            break
    boden = np.array(boden)
    a = (p - boden) @ c
    if len(boden) >= 2 and a[-1] > dicke_mm > a[-2]:
        t = (dicke_mm - a[-2]) / (a[-1] - a[-2])
        boden[-1] = boden[-2] + t * (boden[-1] - boden[-2])
    tauchen = np.full(len(boden), GURNEY_EINTAUCHEN_MM)
    tauchen[0] = 0.0
    boden = boden - np.outer(tauchen, n)
    if spitze_rund:
        r = 0.5 * float(dicke_mm)
        gerade = max(float(hoehe_mm) - r, 0.0)
        oben_hinten = p + n * gerade
        oben_vorn = p - c * float(dicke_mm) + n * gerade
        spitze = _halbkreis(oben_hinten, oben_vorn, n)
        umriss = np.vstack([boden[:1], [oben_hinten], spitze, [oben_vorn], boden[:0:-1]])
    else:
        oben_hinten = p + n * float(hoehe_mm)
        oben_vorn = p - c * float(dicke_mm) + n * float(hoehe_mm)
        umriss = np.vstack([boden[:1], [oben_hinten], [oben_vorn], boden[:0:-1]])

    def flaeche(q):     # Vorzeichen = Umlaufsinn (Gauss)
        return 0.5 * float(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]))
    # Gleicher Umlaufsinn wie das Profil - sonst zeigen die beiden ebenen
    # Flaechen in entgegengesetzte Richtungen und verschmelzen nicht.
    if (flaeche(umriss) > 0) != (flaeche(k) > 0):
        umriss = np.vstack([umriss[:1], umriss[:0:-1]])
    return umriss


def slot_gap(first: PlacedElement, second: PlacedElement) -> tuple[float, np.ndarray, np.ndarray]:
    """Kleinster Abstand zwischen zwei Elementen - der tatsaechliche Spalt.

    Nicht zu verwechseln mit dem eingestellten Hoehenversatz: Der Spalt ist das,
    was die Stroemung sieht, und ergibt sich erst aus Form, Winkel und Lage.
    Rueckgabe: Abstand in mm sowie die beiden naechstgelegenen Punkte.
    """
    a, b = first.contour, second.contour
    distances = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)
    i, j = np.unravel_index(int(np.argmin(distances)), distances.shape)
    return float(distances[i, j]), a[i], b[j]


def slot_verengung(first: PlacedElement, second: PlacedElement) -> tuple[float, float]:
    """Breite des Schlitzes am Eintritt und am Austritt, in mm.

    Eintritt: kleinster Abstand von der Nase des hinteren Elements zum vorderen.
    Austritt: kleinster Abstand von der Hinterkante des vorderen Elements zum
    hinteren. Gilt fuer Flaps (vorne = Vorgaenger) und Slats (vorne = Slat)
    gleichermassen - die Elemente stehen von vorn nach hinten in der Liste.
    Eintritt / Austritt > 1 heisst: der Schlitz verengt sich.
    """
    eintritt = float(np.min(np.linalg.norm(first.contour - second.leading_edge, axis=1)))
    austritt = float(np.min(np.linalg.norm(second.contour - first.trailing_edge, axis=1)))
    return eintritt, austritt


def check_geometry(placed: list[PlacedElement], min_verengung: float = MIN_VERENGUNG) -> list[str]:
    """Ist die Anordnung ueberhaupt baubar? Ohne jeden Bezug auf einen Bauraum.

    Hier geht es nur um Fehler, die eine Geometrie unbrauchbar machen:
    Elemente, die sich durchdringen, und Spalte, die so eng sind, dass sie
    weder zu fertigen noch zu vernetzen waeren. Ob die Anordnung ausserdem
    in irgendeine Kiste passt, ist eine ganz andere Frage - siehe
    check_build_space().
    """
    problems: list[str] = []
    for p in placed:
        if float(p.element.chord_mm) < MIN_SEHNE_MM - 1e-9:
            problems.append(f"Element {p.index + 1}: Sehne nur {float(p.element.chord_mm):.0f} mm "
                            f"(mindestens {MIN_SEHNE_MM:.0f} mm)")
    for a, b in zip(placed, placed[1:]):
        gap = slot_gap(a, b)[0]
        pair = f"Element {a.index + 1} und {b.index + 1}"
        if gap < 1e-6:
            problems.append(f"{pair} durchdringen sich")
        elif gap < MIN_SLOT_MM:
            problems.append(f"{pair}: Spalt nur {gap:.1f} mm (fertigungstechnisch zu eng)")
        else:
            eintritt, austritt = slot_verengung(a, b)
            if min_verengung > 0.0 and eintritt < min_verengung * austritt:
                problems.append(f"{pair}: Schlitz verengt sich nicht (Eintritt {eintritt:.1f} mm, "
                                f"Austritt {austritt:.1f} mm)")
    return problems


def check_build_space(placed: list[PlacedElement], space: BuildSpace) -> list[str]:
    """Dasselbe, zusaetzlich gegen die Grenzen eines Bauraums geprueft.

    Laenge = von der vordersten bis zur hintersten Stelle (Slat
    eingeschlossen), Hoehe = vom tiefsten bis zum hoechsten Punkt.
    """
    problems: list[str] = []
    if not placed:
        return problems

    # Gemessen werden die Ausmasse der ganzen Anordnung: Wo sie ueber der
    # Strasse sitzt, legt erst der Bodenabstand fest (tiefster Punkt auf
    # floor_mm). Damit bleiben genau zwei Fragen: Ist sie zu lang, und
    # reicht sie ueber die Oberkante hinaus?
    punkte = np.vstack([item.contour for item in placed])
    laenge = float(np.ptp(punkte[:, 0]))
    hoehe = float(np.ptp(punkte[:, 1]))
    if laenge > space.depth_mm + 1e-6:
        problems.append(f"Fluegel ist {laenge - space.depth_mm:.0f} mm zu lang "
                        f"({laenge:.0f} statt hoechstens {space.depth_mm:.0f} mm)")
    if hoehe > space.height_mm + 1e-6:
        problems.append(f"Fluegel ragt {hoehe - space.height_mm:.0f} mm ueber die "
                        f"Oberkante des Bauraums")

    return problems + check_geometry(placed)


def summary(placed: list[PlacedElement], space: BuildSpace | None = None) -> dict:
    """Kennwerte der gesamten Anordnung."""
    if not placed:
        return {}

    all_points = np.vstack([item.contour for item in placed])
    gaps = [slot_gap(a, b)[0] for a, b in zip(placed, placed[1:])]

    return {
        "elemente": len(placed),
        "gesamttiefe_mm": float(all_points[:, 0].max() - all_points[:, 0].min()),
        "bauhoehe_mm": float(all_points[:, 1].max() - all_points[:, 1].min()),
        "tiefste_stelle_mm": float(all_points[:, 1].min()),
        "hoechste_stelle_mm": float(all_points[:, 1].max()),
        "hinterster_punkt_mm": float(all_points[:, 0].max()),
        "spalte_mm": gaps,
        "schlitze_mm": [slot_verengung(a, b) for a, b in zip(placed, placed[1:])],
        "sehnensumme_mm": float(sum(item.element.chord_mm for item in placed)),
        "probleme": (check_geometry(placed) if space is None
                     else check_build_space(placed, space)),
    }


def default_wing(dna: ProfileDNA, count: int = 3, space: BuildSpace | None = None,
                 inverted: bool = True, slats: int = 0) -> tuple[list[Element], int]:
    """Eine brauchbare Startanordnung, die in den Bauraum passt.

    Aufbau wie bei einem ueblichen Mehrelementfluegel: nach hinten kuerzer
    werdende Sehnen und steigende Flapwinkel, damit die Stroemung stufenweise
    umgelenkt wird statt an einem einzelnen ueberzogenen Element abzureissen.
    Optional sitzt davor ein Slat.

    Feste Faustwerte reichen dafuer nicht - je nach Elementzahl und Bauraum
    waere die Anordnung sonst zu lang oder zu hoch. Deshalb wird sie hier
    zusammengebaut, vermessen und in ein paar Durchgaengen passend skaliert.

    Rueckgabe: die Elemente und der Index des Hauptelements.
    """
    space = space or BuildSpace()
    count = max(1, min(int(count), 8))
    slats = max(0, min(int(slats), count - 1))
    main_index = slats
    flaps = count - slats - 1

    # Gesamte Umlenkung auf alle Flaps verteilen, aber nach oben begrenzt.
    total_turn = min(9.0 * flaps, 45.0)
    angles = [3.0 + (total_turn * i / max(flaps, 1)) for i in range(flaps + 1)]
    # Slats stehen flacher als das Hauptelement und sitzen vor ihm.
    angles = [angles[0] - 4.0] * slats + angles

    weights = np.array([0.8**i for i in range(flaps + 1)])
    chords = list(weights / weights.sum() * (space.depth_mm * 1.1))
    chords = [chords[0] * 0.30] * slats + chords  # Slats sind deutlich kuerzer
    chords = np.array(chords)

    gaps = np.array([max(0.018 * c, MIN_SLOT_MM + 1.0) for c in chords])

    def build(chords):
        elements = []
        for i in range(count):
            parameters = np.zeros(dna.n_parameters)
            parameters[0] = 0.10    # etwas Dicke
            parameters[1] = 0.25    # deutliche Woelbung
            parameters[-1] = 0.008  # Hinterkante 0,8 % der Sehne
            if i < slats:
                name = "Slat" if slats == 1 else f"Slat {slats - i}"
            elif i == main_index:
                name = "Hauptelement"
            else:
                name = f"Flap {i - main_index}"
            elements.append(Element(
                parameters=parameters,
                chord_mm=float(chords[i]),
                angle_deg=float(angles[i]),
                height_mm=space.floor_mm + 0.10 * space.height_mm,
                overlap_mm=float(0.05 * chords[i]),
                gap_mm=float(gaps[i]),
                name=name,
            ))
        return elements

    target_depth = space.depth_mm * 0.92
    elements = build(chords)
    for _ in range(4):
        placed = assemble(dna, elements, inverted, main_index)
        points = np.vstack([item.contour for item in placed])
        depth = float(points[:, 0].max() - points[:, 0].min())
        chords = chords * (target_depth / depth if depth > 1e-6 else 1.0)
        elements = build(chords)

    # Zum Schluss so hoch setzen, dass der tiefste Punkt knapp ueber dem
    # Mindestabstand liegt.
    placed = assemble(dna, elements, inverted, main_index)
    lowest = min(float(item.contour[:, 1].min()) for item in placed)
    lift = space.floor_mm + 0.04 * space.height_mm - lowest
    for element in elements:
        element.height_mm += lift

    return elements, main_index
