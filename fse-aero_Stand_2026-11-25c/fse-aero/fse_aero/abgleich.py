"""
Abgleich: stimmt die STEP aus dem CAD mit dem ueberein, was das Skript wollte?

Warum es diesen Schritt braucht
-------------------------------
Die Kette laeuft im Kreis:

    Python  ->  profil.txt + Uebersicht  ->  SolidWorks  ->  geometrie.step

Zwischen der zweiten und der dritten Station sitzt ein Makro, das die Punkte
skaliert, dreht und versetzt. Genau dort geht es schief, und zwar leise: Wird
erst versetzt und dann skaliert, sieht der Fluegel auf dem Bildschirm voellig
richtig aus - nur sind die Spalte um denselben Faktor mitgeschrumpft. Bei
halber Sehne wird aus 8 mm Slot Gap ein 4 mm Slot Gap, und die Simulation
rechnet anschliessend tagelang eine Geometrie durch, die niemand entworfen
hat.

Dieses Modul misst deshalb nach. Es liest die STEP, die aus dem CAD
herauskommt, legt einen Schnitt hindurch und vergleicht die Kontur Punkt fuer
Punkt mit derjenigen, die aus der Punktdatei und der Uebersicht folgt.

Der entscheidende Kniff: die Sollkontur wird NICHT aus dem Erbgut gebaut,
sondern aus genau den Dateien, die das Makro bekommen hat. Damit prueft der
Abgleich nicht die Optimierung, sondern die Uebergabe - also das, was
tatsaechlich unsicher ist.

Was gemeldet wird
-----------------
    Abweichung       groesster Abstand zwischen Ist- und Sollkontur, in mm.
                     In beide Richtungen gemessen: fremde Punkte auf der
                     Sollkontur UND fehlende Bereiche der Sollkontur.
    Sehne je Element gemessen entlang der Sehnenrichtung
    Nasenlage        wo die Nase im CAD tatsaechlich sitzt
    Spalte           engste Stelle zwischen benachbarten Elementen

Die Spalte sind die eigentliche Fangfrage. Sehne und Form koennen stimmen,
waehrend die Spalte falsch sind - das ist der Fingerabdruck einer vertauschten
Reihenfolge von Skalieren und Versetzen.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import solidworks

# Voreingestellte Schranken. Sie sind bewusst enger als die Fertigungs-
# toleranz: Hier geht es nicht um Bauteilgenauigkeit, sondern darum, ob CAD
# und Skript dasselbe meinen. Ein CAD, das eine Spline durch dieselben Punkte
# legt, liegt typisch im Hundertstel-Bereich.
TOLERANZ_KONTUR_MM = 0.20
TOLERANZ_SEHNE_MM = 0.50
TOLERANZ_SPALT_MM = 0.30
# Hoehe ueber der Strasse: tiefster Punkt plus nase_ueber_strasse_mm muss den
# Bodenabstand auf fuenf Hundertstel genau treffen (reine Rechnung, keine Messung).
TOLERANZ_HOEHE_MM = 0.05

# Wie dicht die STEP-Kurven abgetastet werden - Punktabstand in Millimetern.
# Ueber den Abstand statt ueber eine feste Punktzahl je Kante, weil im Schnitt
# beides vorkommt: lange gerade Stuecke und die enge Nase. Der Wert bestimmt
# zugleich die Messgenauigkeit fuer die Spalte, denn dort werden Abstaende
# zwischen zwei abgetasteten Konturen gemessen.
ABTASTUNG_MM = 0.05
# Obergrenze je Kante, nur als Notbremse gegen eine entartete Kurve. Sie muss
# grosszuegig sein: Kommt die Kontur als EINE lange Spline statt als viele
# kurze Kanten - so schreibt es dieses Programm selbst -, braucht schon ein
# einzelnes Profil ueber 20000 Punkte. Eine zu knappe Grenze taeuscht dann
# eine Abweichung vor, die es gar nicht gibt: Gemessen wird ja der Abstand
# zum naechsten abgetasteten Punkt, und der kann nicht kleiner sein als der
# halbe Punktabstand.
PUNKTE_JE_KANTE_MAX = 100_000


class AbgleichFehler(RuntimeError):
    """Die STEP liess sich nicht lesen oder enthaelt keine Kontur."""


# ----------------------------------------------------------------------
# Sollseite: aus den Dateien, die das Makro bekommen hat
# ----------------------------------------------------------------------


def lies_parameter(pfad: str | Path) -> dict[str, str]:
    """Die Uebersichtsdatei als flaches Woerterbuch.

    Bewusst genauso schlicht gelesen, wie ein VBA-Makro es lesen wuerde -
    Zeile trennen am ersten Gleichheitszeichen, alles hinter '#' ist
    Kommentar. Wenn das hier durchgeht, geht es auch im Makro durch.
    """
    werte: dict[str, str] = {}
    for zeile in Path(pfad).read_text(encoding="ascii", errors="replace").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile or "=" not in zeile:
            continue
        schluessel, wert = zeile.split("=", 1)
        werte[schluessel.strip()] = wert.strip()
    return werte


def _zahl(werte: dict[str, str], schluessel: str, ersatz: float | None = None) -> float:
    if schluessel in werte:
        try:
            return float(werte[schluessel])
        except ValueError as fehler:
            raise AbgleichFehler(
                f"{schluessel} ist keine Zahl: {werte[schluessel]!r}") from fehler
    if ersatz is None:
        raise AbgleichFehler(f"{schluessel} fehlt in der Uebersichtsdatei")
    return float(ersatz)


def _drehen(punkte: np.ndarray, grad: float) -> np.ndarray:
    """Dreht um den Ursprung, positiver Winkel gegen den Uhrzeigersinn."""
    bogen = np.radians(float(grad))
    c, s = np.cos(bogen), np.sin(bogen)
    return punkte @ np.array([[c, s], [-s, c]])


@dataclass
class Sollelement:
    """Ein Element, so wie es nach den Uebergabedateien aussehen muss."""

    nummer: int
    name: str
    kontur: np.ndarray        # (N, 2) in mm, geschlossen (letzter = erster)
    sehne_mm: float
    drehung_grad: float
    nase_mm: np.ndarray       # (2,)

    @property
    def hinterkante_mm(self) -> np.ndarray:
        richtung = _drehen(np.array([[1.0, 0.0]]), self.drehung_grad)[0]
        return self.nase_mm + self.sehne_mm * richtung


def sollkonturen(ordner: str | Path) -> list[Sollelement]:
    """Baut aus Punktdatei und Uebersicht die erwartete Geometrie in mm.

    Das ist genau die Rechnung, die das Makro im CAD ausfuehren soll - hier
    noch einmal unabhaengig davon nachvollzogen. Reihenfolge: skalieren,
    drehen um die Nase, versetzen.
    """
    ordner = Path(ordner)
    try:
        werte = lies_parameter(solidworks.finde_uebersicht(ordner))
    except FileNotFoundError as fehler:
        raise AbgleichFehler(str(fehler)) from fehler
    anzahl = int(_zahl(werte, "anzahl_elemente"))

    elemente: list[Sollelement] = []
    for n in range(1, anzahl + 1):
        datei = ordner / werte.get(f"element_{n}_datei",
                                   solidworks.punktdatei(n, anzahl))
        if not datei.exists():
            raise AbgleichFehler(f"Punktdatei fehlt: {datei}")

        roh = np.loadtxt(datei, usecols=(0, 1))
        if roh.ndim != 2 or len(roh) < 10:
            raise AbgleichFehler(f"{datei.name} enthaelt keine brauchbare Punktliste")

        sehne = _zahl(werte, f"element_{n}_sehne_mm")
        # Der Drehwinkel wird bevorzugt als reine Drehung gelesen. Der
        # Anstellwinkel allein reicht nicht: bei einem Abtriebsfluegel dreht
        # ein positiver Anstellwinkel andersherum als beim Auftriebsfluegel.
        drehung = _zahl(werte, f"element_{n}_drehung_grad",
                        _zahl(werte, f"element_{n}_winkel_grad", 0.0))
        versatz = np.array([_zahl(werte, f"element_{n}_versatz_x_mm", 0.0),
                            _zahl(werte, f"element_{n}_versatz_y_mm", 0.0)])

        kontur = _drehen(roh * sehne, drehung) + versatz
        kontur = np.vstack([kontur, kontur[:1]])   # Linienzug schliessen

        elemente.append(Sollelement(
            nummer=n, name=werte.get(f"element_{n}_name", f"Element {n}"),
            kontur=kontur, sehne_mm=sehne, drehung_grad=drehung,
            nase_mm=versatz))

    # Lage: In der STEP liegt der vorderste Punkt des Hauptelements im
    # Ursprung (0, 0, 0) - mit und ohne Bodenabstand. Die Verschiebung wird
    # hier aus den eigenen Sollkonturen bestimmt, nicht aus dem, was der
    # Geometriebau gerechnet hat. Liegt die STEP woanders, faellt das beim
    # Konturvergleich auf. Die Hoehe ueber der Strasse prueft
    # hoehe_pruefen() getrennt.
    try:
        haupt = int(float(werte.get("hauptelement", "1"))) - 1
    except ValueError as fehler:
        raise AbgleichFehler("hauptelement in der Uebersicht ist keine Zahl") from fehler
    if not 0 <= haupt < len(elemente):
        raise AbgleichFehler(f"hauptelement = {haupt + 1}, es gibt aber nur "
                             f"{len(elemente)} Element(e)")
    vorne = elemente[haupt].kontur
    schub = -vorne[int(np.argmin(vorne[:, 0]))]
    for e in elemente:
        e.kontur = e.kontur + schub
        e.nase_mm = e.nase_mm + schub
    return elemente


def hoehe_pruefen(ordner: str | Path, soll: list[Sollelement] | None = None,
                  toleranz_mm: float = TOLERANZ_HOEHE_MM) -> tuple[str | None, dict]:
    """Stellt nase_ueber_strasse_mm den tiefsten Punkt wirklich auf den
    Bodenabstand?

    Das ist die Zahl, mit der das Makro den Fluegel in Star-CCM+ nach oben
    schiebt. Stimmt sie nicht, rechnet die Simulation bei falscher Hoehe -
    und der Bodeneffekt ist der staerkste Einfluss auf den Abtrieb. Deshalb
    hier unabhaengig nachgerechnet: tiefster Punkt der Sollkonturen plus
    Nasenhoehe muss den Bodenabstand ergeben.

    Rueckgabe: (Meldung oder None, Werte fuer den Bericht).
    """
    ordner = Path(ordner)
    werte = lies_parameter(solidworks.finde_uebersicht(ordner))
    if "bodenabstand_mm" not in werte:
        return None, {}
    soll = soll if soll is not None else sollkonturen(ordner)
    boden = _zahl(werte, "bodenabstand_mm")
    tiefster = min(float(e.kontur[:, 1].min()) for e in soll)
    if "nase_ueber_strasse_mm" not in werte:
        return ("Hoehe: nase_ueber_strasse_mm fehlt in der Uebersicht - das Makro "
                "wuesste nicht, wie hoch es den Fluegel stellen soll"), {
                    "bodenabstand_mm": boden, "durchhang_mm": -tiefster}
    nase = _zahl(werte, "nase_ueber_strasse_mm")
    ist = nase + tiefster
    daten = {"bodenabstand_mm": boden, "nase_ueber_strasse_mm": nase,
             "durchhang_mm": -tiefster, "tiefster_punkt_ueber_strasse_mm": ist}
    if abs(ist - boden) > toleranz_mm:
        return (f"Hoehe: mit nase_ueber_strasse_mm = {nase:.2f} laege der tiefste "
                f"Punkt {ist:.2f} mm ueber der Strasse statt {boden:.2f} mm"), daten
    return None, daten


# ----------------------------------------------------------------------
# Istseite: die STEP aus dem CAD
# ----------------------------------------------------------------------


def lies_step(pfad: str | Path, schnitt_z: float | None = None) -> np.ndarray:
    """Holt die Profilkontur aus einer STEP-Datei als Punktwolke in mm.

    Die STEP kann zweierlei enthalten: flache Kurven in der Ebene z = 0 (so
    exportiert dieses Programm selbst) oder einen ueber die Spannweite
    ausgetragenen Koerper (so kommt sie aus SolidWorks). Beides wird
    unterstuetzt - im ersten Fall werden die Kurven direkt abgetastet, im
    zweiten wird auf halber Spannweite ein Schnitt gelegt.

    Auf halber Spannweite und nicht am Rand, weil dort keine Verrundung und
    keine Endscheibe sitzt.
    """
    try:
        from OCP.BRep import BRep_Tool
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
        from OCP.BRepBndLib import BRepBndLib
        from OCP.Bnd import Bnd_Box
        from OCP.GCPnts import GCPnts_AbscissaPoint, GCPnts_QuasiUniformAbscissa
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import TopAbs_EDGE, TopAbs_SOLID
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    except ImportError as fehler:  # pragma: no cover
        raise AbgleichFehler(
            "Zum Nachmessen der STEP wird der CAD-Kern OpenCascade gebraucht.\n"
            "  pip install cadquery-ocp") from fehler

    pfad = Path(pfad)
    if not pfad.exists():
        raise AbgleichFehler(f"STEP-Datei fehlt: {pfad}")

    leser = STEPControl_Reader()
    if leser.ReadFile(str(pfad)) != IFSelect_RetDone:
        raise AbgleichFehler(f"{pfad.name} liess sich nicht lesen - keine gueltige STEP")
    leser.TransferRoots()
    form = leser.OneShape()

    kasten = Bnd_Box()
    BRepBndLib.Add_s(form, kasten)
    if kasten.IsVoid():
        raise AbgleichFehler(f"{pfad.name} enthaelt keine Geometrie")
    zmin = kasten.CornerMin().Z()
    zmax = kasten.CornerMax().Z()

    def kanten_abtasten(shape) -> np.ndarray:
        punkte: list[tuple[float, float]] = []
        sucher = TopExp_Explorer(shape, TopAbs_EDGE)
        while sucher.More():
            kante = TopoDS.Edge(sucher.Current())
            sucher.Next()
            if BRep_Tool.Degenerated_s(kante):
                continue
            kurve = BRepAdaptor_Curve(kante)
            laenge = GCPnts_AbscissaPoint.Length_s(kurve)
            anzahl = int(min(max(2, laenge / ABTASTUNG_MM + 1), PUNKTE_JE_KANTE_MAX))
            verteilung = GCPnts_QuasiUniformAbscissa(kurve, anzahl)
            if verteilung.IsDone():
                parameter = [verteilung.Parameter(i) for i in range(1, verteilung.NbPoints() + 1)]
            else:
                # Mini-Studie 13.11.2026: Bei manchen Schnittkurven gibt die
                # gleichmaessige Abtastung nach Bogenlaenge auf. Frueher
                # wurde die Kante dann uebersprungen - und mit ihr ein ganzes
                # Element ("Sollkontur fehlt im CAD", obwohl die STEP stimmte).
                # Ersatzweise gleichmaessig im Kurvenparameter abtasten, dichter,
                # weil die Punkte dann ungleich verteilt sein koennen.
                erster, letzter = kurve.FirstParameter(), kurve.LastParameter()
                n = min(4 * anzahl, 4 * PUNKTE_JE_KANTE_MAX)
                parameter = list(np.linspace(erster, letzter, max(n, 2)))
            for t in parameter:
                p = kurve.Value(t)
                punkte.append((p.X(), p.Y()))
        return np.asarray(punkte, dtype=float)

    flach = (zmax - zmin) < 1e-6
    if flach:
        # Reine Kurven in einer Ebene - ein Schnitt waere entartet.
        wolke = kanten_abtasten(form)
    else:
        z = float(schnitt_z) if schnitt_z is not None else 0.5 * (zmin + zmax)
        ebene = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))

        def schneiden(shape) -> np.ndarray:
            # Mini-Studie 13.11.2026: Mit Approximation(True) liefert der
            # Schnitt einer Spline-Flaeche gelegentlich nur die kurze Kante
            # der stumpfen Hinterkante - das ganze Element "fehlte" dann,
            # obwohl die STEP stimmte (3 von 24 Kandidaten). Deshalb beide
            # Varianten rechnen und die mit mehr Kontur nehmen.
            beste = np.empty((0, 2))
            for naeherung in (True, False):
                schnitt = BRepAlgoAPI_Section(shape, ebene)
                schnitt.ComputePCurveOn1(False)
                schnitt.Approximation(naeherung)
                schnitt.Build()
                if not schnitt.IsDone():
                    continue
                punkte = kanten_abtasten(schnitt.Shape())
                if len(punkte) > len(beste):
                    beste = punkte
            return beste

        # Jeden Koerper einzeln schneiden, damit ein misslungener Schnitt
        # nur dieses Element betrifft und sich gezielt wiederholen laesst.
        koerper = []
        sucher = TopExp_Explorer(form, TopAbs_SOLID)
        while sucher.More():
            koerper.append(sucher.Current())
            sucher.Next()
        if koerper:
            teile = [schneiden(k) for k in koerper]
            teile = [t for t in teile if len(t)]
            wolke = np.vstack(teile) if teile else np.empty((0, 2))
        else:
            wolke = schneiden(form)
        if len(wolke) < 10:
            # Der Koerper besteht offenbar nur aus Flaechen ohne Volumen -
            # dann treffen die Kanten die Ebene nicht. Ersatzweise die
            # Kanten nehmen, die ohnehin in einer Ebene liegen.
            wolke = kanten_abtasten(form)

    if len(wolke) < 10:
        raise AbgleichFehler(
            f"{pfad.name}: im Schnitt sind keine Konturen zu finden. "
            "Enthaelt die Datei wirklich den Fluegel?")
    return wolke


# ----------------------------------------------------------------------
# Vergleich
# ----------------------------------------------------------------------


def _abstand_zu_linienzug(punkte: np.ndarray, linie: np.ndarray) -> np.ndarray:
    """Kuerzester Abstand jedes Punktes zum Linienzug - zu den Strecken, nicht
    zu den Stuetzpunkten.

    Der Unterschied ist nicht akademisch: Wer nur Stuetzpunkt zu Stuetzpunkt
    misst, bekommt bei unterschiedlich feiner Abtastung eine Abweichung
    gemeldet, die es gar nicht gibt.
    """
    a, b = linie[:-1], linie[1:]
    ab = b - a
    laenge2 = np.einsum("ij,ij->i", ab, ab)
    laenge2 = np.where(laenge2 < 1e-18, 1e-18, laenge2)

    ergebnis = np.empty(len(punkte))
    # In Bloecken, damit die Matrix bei vielen Punkten nicht den Speicher sprengt.
    block = max(1, int(4_000_000 / max(len(a), 1)))
    for i in range(0, len(punkte), block):
        p = punkte[i:i + block]
        ap = p[:, None, :] - a[None, :, :]
        t = np.clip(np.einsum("psi,si->ps", ap, ab) / laenge2, 0.0, 1.0)
        fuss = a[None, :, :] + t[:, :, None] * ab[None, :, :]
        ergebnis[i:i + block] = np.min(
            np.linalg.norm(p[:, None, :] - fuss, axis=2), axis=1)
    return ergebnis


@dataclass
class Elementbefund:
    nummer: int
    name: str
    punkte: int
    abweichung_max_mm: float
    abweichung_rms_mm: float
    luecke_max_mm: float          # Sollbereiche, die im CAD fehlen
    sehne_soll_mm: float
    sehne_ist_mm: float
    nase_soll_mm: tuple[float, float]
    nase_ist_mm: tuple[float, float]

    @property
    def sehnenfehler_mm(self) -> float:
        return abs(self.sehne_ist_mm - self.sehne_soll_mm)

    @property
    def nasenfehler_mm(self) -> float:
        return float(np.linalg.norm(np.array(self.nase_ist_mm) - np.array(self.nase_soll_mm)))


@dataclass
class Bericht:
    step: str
    ordner: str
    elemente: list[Elementbefund] = field(default_factory=list)
    spalte_soll_mm: list[float] = field(default_factory=list)
    spalte_ist_mm: list[float] = field(default_factory=list)
    punkte_gesamt: int = 0
    meldungen: list[str] = field(default_factory=list)
    hoehe: dict = field(default_factory=dict)     # siehe hoehe_pruefen()
    # Zur Information, kein Fehler (z. B. Gurney-Flap ausgenommen, V8)
    hinweise: list[str] = field(default_factory=list)

    @property
    def abweichung_max_mm(self) -> float:
        if not self.elemente:
            return float("inf")
        return max(max(e.abweichung_max_mm, e.luecke_max_mm) for e in self.elemente)

    @property
    def spaltfehler_max_mm(self) -> float:
        if not self.spalte_soll_mm:
            return 0.0
        return max(abs(i - s) for s, i in zip(self.spalte_soll_mm, self.spalte_ist_mm))

    @property
    def bestanden(self) -> bool:
        return not self.meldungen


def vergleiche(ordner: str | Path, step: str | Path,
               toleranz_kontur_mm: float = TOLERANZ_KONTUR_MM,
               toleranz_sehne_mm: float = TOLERANZ_SEHNE_MM,
               toleranz_spalt_mm: float = TOLERANZ_SPALT_MM,
               schnitt_z: float | None = None) -> Bericht:
    """Misst die STEP gegen die Uebergabedateien im selben Ordner nach."""
    ordner = Path(ordner)
    soll = sollkonturen(ordner)
    wolke = lies_step(step, schnitt_z=schnitt_z)

    bericht = Bericht(step=str(step), ordner=str(ordner), punkte_gesamt=len(wolke))

    # V8 (23.11.2026): Ein Gurney-Flap gehoert nicht zur Profilkontur. Seine
    # Punkte und das kurze Stueck Oberflaeche, auf dem er sitzt, bleiben beim
    # Konturvergleich aussen vor; seine Hoehe steht in der Meldung.
    gurney_umriss, gurney_element = _gurney_umriss(ordner, soll)
    if gurney_umriss is not None:
        innen = _im_umriss(wolke, gurney_umriss, GURNEY_RAND_MM)
        wolke = wolke[~innen]
        bericht.hinweise.append(
            f"Gurney-Flap an Element {gurney_element + 1}: {int(innen.sum())} Punkte der Leiste "
            "aus dem Konturvergleich ausgenommen")

    # V12 (23.11.2026): Die runde Kappe an der Hinterkante des letzten
    # Elements steht nicht in den Punktdateien (dort endet das Profil mit der
    # stumpfen Kante). Bogen und Kante bleiben beim Vergleich aussen vor.
    kappe_umriss, kappe_element = _kappe_umriss(ordner, soll)
    if kappe_umriss is not None:
        innen = _im_umriss(wolke, kappe_umriss, GURNEY_RAND_MM)
        wolke = wolke[~innen]
        bericht.hinweise.append(
            f"Runde Hinterkante an Element {kappe_element + 1} (T 2.4.1): {int(innen.sum())} "
            "Punkte des Bogens aus dem Konturvergleich ausgenommen")

    # Jeden gemessenen Punkt dem Element zuordnen, dem er am naechsten liegt.
    # Bei sauberer Geometrie ist das eindeutig; ueberlappen sich Elemente im
    # CAD, faellt es gleich mit auf.
    abstaende = np.column_stack([_abstand_zu_linienzug(wolke, e.kontur) for e in soll])
    zuordnung = np.argmin(abstaende, axis=1)

    for i, element in enumerate(soll):
        eigene = wolke[zuordnung == i]
        if len(eigene) < 10:
            bericht.meldungen.append(
                f"Element {element.nummer}: im CAD nicht wiederzufinden "
                f"(nur {len(eigene)} Punkte in seiner Naehe)")
            bericht.elemente.append(Elementbefund(
                nummer=element.nummer, name=element.name, punkte=len(eigene),
                abweichung_max_mm=float("inf"), abweichung_rms_mm=float("inf"),
                luecke_max_mm=float("inf"),
                sehne_soll_mm=element.sehne_mm, sehne_ist_mm=0.0,
                nase_soll_mm=tuple(element.nase_mm), nase_ist_mm=(0.0, 0.0)))
            continue

        d = abstaende[zuordnung == i, i]
        # Andersherum messen: liegt jeder Sollpunkt auch nah an etwas Gemessenem?
        # Ohne diese Richtung bliebe ein im CAD fehlendes Stueck unbemerkt,
        # solange nur alles Vorhandene richtig sitzt.
        sollpunkte = _verdichten(element.kontur)
        if gurney_umriss is not None and i == gurney_element:
            sollpunkte = sollpunkte[~_im_umriss(sollpunkte, gurney_umriss, GURNEY_RAND_MM)]
        if kappe_umriss is not None and i == kappe_element:
            sollpunkte = sollpunkte[~_im_umriss(sollpunkte, kappe_umriss, GURNEY_RAND_MM)]
        luecke = float(np.max(_abstand_zur_wolke(sollpunkte, eigene)))

        # Sehne und Nase entlang der eigenen Sehnenrichtung messen.
        richtung = _drehen(np.array([[1.0, 0.0]]), element.drehung_grad)[0]
        projektion = eigene @ richtung
        nase_ist = eigene[int(np.argmin(projektion))]
        sehne_ist = float(projektion.max() - projektion.min())

        bericht.elemente.append(Elementbefund(
            nummer=element.nummer, name=element.name, punkte=len(eigene),
            abweichung_max_mm=float(np.max(d)),
            abweichung_rms_mm=float(np.sqrt(np.mean(d ** 2))),
            luecke_max_mm=luecke,
            sehne_soll_mm=element.sehne_mm, sehne_ist_mm=sehne_ist,
            nase_soll_mm=(float(element.nase_mm[0]), float(element.nase_mm[1])),
            nase_ist_mm=(float(nase_ist[0]), float(nase_ist[1]))))

    # Spalte: die eigentliche Fangfrage nach der Reihenfolge der Operationen.
    werte = lies_parameter(solidworks.finde_uebersicht(ordner))
    for n in range(1, len(soll)):
        schluessel = f"spalt_{n}_{n + 1}_mm"
        if schluessel not in werte:
            continue
        bericht.spalte_soll_mm.append(float(werte[schluessel]))
        a = wolke[zuordnung == n - 1]
        b = wolke[zuordnung == n]
        if len(a) < 10 or len(b) < 10:
            bericht.spalte_ist_mm.append(float("nan"))
            continue
        bericht.spalte_ist_mm.append(float(np.min(_abstand_zur_wolke(a, b))))

    _bewerten(bericht, toleranz_kontur_mm, toleranz_sehne_mm, toleranz_spalt_mm)
    meldung, bericht.hoehe = hoehe_pruefen(ordner, soll)
    if meldung:
        bericht.meldungen.append(meldung)
    return bericht


# Rand um die Gurney-Leiste, innerhalb dessen nicht verglichen wird (mm)
GURNEY_RAND_MM = 0.3


def _gurney_umriss(ordner: Path, soll: list) -> tuple[np.ndarray | None, int]:
    """Umriss der Gurney-Leiste aus der Uebersicht (None ohne Gurney)."""
    from . import kern, wing
    werte = lies_parameter(solidworks.finde_uebersicht(ordner))
    try:
        gurney = kern.gurney_aus_werten(werte)
    except kern.KernFehler as fehler:
        raise AbgleichFehler(str(fehler)) from fehler
    if gurney is None:
        return None, -1
    nummer, hoehe, dicke, nach_oben, rund = gurney
    if not 0 <= nummer < len(soll):
        raise AbgleichFehler(f"gurney_element = {nummer + 1}, es gibt aber nur {len(soll)} Elemente")
    kontur = soll[nummer].kontur[:-1]          # ohne den schliessenden Punkt
    scharf = len(kontur) % 2 == 0
    je_seite = (len(kontur) + 2) // 2 if scharf else (len(kontur) + 1) // 2
    return wing.gurney_punkte(kontur, je_seite, scharf, hoehe, dicke, nach_oben,
                              spitze_rund=rund), nummer


def _kappe_umriss(ordner: Path, soll: list) -> tuple[np.ndarray | None, int]:
    """V12: Umriss der runden Hinterkanten-Kappe (None ohne)."""
    from . import kern, wing
    werte = lies_parameter(solidworks.finde_uebersicht(ordner))
    try:
        nummer = kern.hinterkante_rund_aus_werten(werte)
    except kern.KernFehler as fehler:
        raise AbgleichFehler(str(fehler)) from fehler
    if nummer is None:
        return None, -1
    if not 0 <= nummer < len(soll):
        raise AbgleichFehler(f"hinterkante_rund_element = {nummer + 1}, es gibt aber nur "
                             f"{len(soll)} Elemente")
    kontur = soll[nummer].kontur[:-1]
    scharf = len(kontur) % 2 == 0
    je_seite = (len(kontur) + 2) // 2 if scharf else (len(kontur) + 1) // 2
    return wing.kappe_punkte(kontur, je_seite, scharf), nummer


def _im_umriss(punkte: np.ndarray, umriss: np.ndarray, rand_mm: float) -> np.ndarray:
    """Welche Punkte liegen im Umriss oder hoechstens rand_mm daneben?"""
    from matplotlib.path import Path as Pfad
    punkte = np.asarray(punkte, dtype=float)
    if len(punkte) == 0:
        return np.zeros(0, dtype=bool)
    innen = Pfad(umriss).contains_points(punkte)
    zu = np.vstack([umriss, umriss[:1]])
    return innen | (_abstand_zu_linienzug(punkte, zu) <= rand_mm)


def _abstand_zur_wolke(punkte: np.ndarray, wolke: np.ndarray) -> np.ndarray:
    """Abstand jedes Punktes zum naechstgelegenen Punkt einer Wolke.

    Anders als beim Linienzug gibt es hier keine Reihenfolge - die Punkte
    kommen kantenweise aus dem CAD-Kern und liessen sich nur mit einigem
    Aufwand zu einem Umriss sortieren. Stattdessen wird dicht genug
    abgetastet (siehe ABTASTUNG_MM), sodass der Abstand zum naechsten Punkt
    dem Abstand zur Kurve bis auf einen Bruchteil eines Zehntelmillimeters
    entspricht.
    """
    try:
        from scipy.spatial import cKDTree
    except ImportError:                              # pragma: no cover
        d = np.linalg.norm(punkte[:, None, :] - wolke[None, :, :], axis=2)
        return d.min(axis=1)
    abstand, _ = cKDTree(wolke).query(punkte, k=1)
    return np.asarray(abstand, dtype=float)


def _verdichten(linie: np.ndarray, schritt_mm: float = ABTASTUNG_MM) -> np.ndarray:
    """Legt Zwischenpunkte auf einen Linienzug.

    Gebraucht fuer die Gegenrichtung der Messung: Damit eine im CAD fehlende
    Stelle auffaellt, muss die Sollkontur engmaschiger abgetastet sein als
    ihre eigenen Stuetzpunkte - sonst rutscht eine kleine Luecke zwischen
    zwei Stuetzpunkten hindurch.
    """
    a, b = linie[:-1], linie[1:]
    laengen = np.linalg.norm(b - a, axis=1)
    stuecke = [linie[:1]]
    for start, ende, laenge in zip(a, b, laengen):
        n = int(max(1, np.ceil(laenge / schritt_mm)))
        t = np.linspace(0.0, 1.0, n + 1)[1:, None]
        stuecke.append(start + t * (ende - start))
    return np.vstack(stuecke)


def _bewerten(bericht: Bericht, kontur: float, sehne: float, spalt: float) -> None:
    for e in bericht.elemente:
        if e.punkte < 10:
            continue
        if e.abweichung_max_mm > kontur:
            bericht.meldungen.append(
                f"Element {e.nummer}: Kontur weicht bis zu "
                f"{e.abweichung_max_mm:.3f} mm ab (erlaubt {kontur:.2f} mm)")
        if e.luecke_max_mm > kontur:
            bericht.meldungen.append(
                f"Element {e.nummer}: bis zu {e.luecke_max_mm:.3f} mm der "
                "Sollkontur fehlen im CAD")
        if e.sehnenfehler_mm > sehne:
            bericht.meldungen.append(
                f"Element {e.nummer}: Sehne {e.sehne_ist_mm:.2f} mm statt "
                f"{e.sehne_soll_mm:.2f} mm - falsch skaliert")
        if e.nasenfehler_mm > sehne:
            bericht.meldungen.append(
                f"Element {e.nummer}: Nase liegt {e.nasenfehler_mm:.2f} mm "
                "neben der vorgegebenen Lage")

    for i, (s, ist) in enumerate(zip(bericht.spalte_soll_mm, bericht.spalte_ist_mm), 1):
        if not np.isfinite(ist):
            continue
        if abs(ist - s) > spalt:
            hinweis = ""
            # Der klassische Fehler hat eine Handschrift: alle Spalte sind um
            # denselben Faktor daneben, weil vor dem Skalieren versetzt wurde.
            if s > 1e-6 and abs(ist / s - 1.0) > 0.05:
                hinweis = (f" - das sind {100.0 * ist / s:.0f} % vom Sollwert. "
                           "Pruefe, ob das Makro erst versetzt und dann skaliert")
            bericht.meldungen.append(
                f"Spalt {i}-{i + 1}: {ist:.2f} mm statt {s:.2f} mm{hinweis}")


# ----------------------------------------------------------------------
# Ausgabe
# ----------------------------------------------------------------------


def als_text(bericht: Bericht) -> str:
    zeilen = [
        "FSE Aero - Abgleich CAD gegen Skript",
        "=" * 60,
        f"STEP    {bericht.step}",
        f"Vorgabe {bericht.ordner}",
        f"{bericht.punkte_gesamt} Punkte im Schnitt gemessen",
        "",
        f"{'Element':16s} {'Sehne soll':>11s} {'Sehne ist':>10s} "
        f"{'Abweichung':>11s} {'Luecke':>8s}",
    ]
    for e in bericht.elemente:
        zeilen.append(
            f"{e.name[:16]:16s} {e.sehne_soll_mm:9.2f} mm {e.sehne_ist_mm:8.2f} mm "
            f"{e.abweichung_max_mm:9.3f} mm {e.luecke_max_mm:6.3f} mm")

    if bericht.spalte_soll_mm:
        zeilen += ["", "Spalte"]
        for i, (s, ist) in enumerate(zip(bericht.spalte_soll_mm,
                                         bericht.spalte_ist_mm), 1):
            zeilen.append(f"  {i}-{i + 1}   soll {s:6.2f} mm   ist {ist:6.2f} mm")

    if bericht.hoehe.get("nase_ueber_strasse_mm") is not None:
        h = bericht.hoehe
        zeilen += ["", "Hoehe fuer die Simulation (Nase des Hauptelements im Ursprung)",
                   f"  tiefster Punkt {h['durchhang_mm']:6.2f} mm unter der Nase",
                   f"  Nase           {h['nase_ueber_strasse_mm']:6.2f} mm ueber der Strasse",
                   f"  tiefster Punkt {h['tiefster_punkt_ueber_strasse_mm']:6.2f} mm ueber der "
                   f"Strasse (soll {h['bodenabstand_mm']:.2f})"]

    zeilen += [""]
    if bericht.bestanden:
        zeilen.append(f"BESTANDEN - groesste Abweichung "
                      f"{bericht.abweichung_max_mm:.3f} mm")
    else:
        zeilen.append("NICHT BESTANDEN")
        for m in bericht.meldungen:
            zeilen.append(f"  - {m}")
    for h in bericht.hinweise:
        zeilen.append(f"  Hinweis: {h}")
    return "\n".join(zeilen) + "\n"


def schreibe_bericht(bericht: Bericht, ordner: str | Path) -> list[Path]:
    """Legt abgleich.txt und abgleich.json neben die STEP."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)

    text = ordner / "abgleich.txt"
    text.write_text(als_text(bericht), encoding="utf-8")

    daten = {
        "step": bericht.step,
        "ordner": bericht.ordner,
        "bestanden": bericht.bestanden,
        "abweichung_max_mm": bericht.abweichung_max_mm,
        "spaltfehler_max_mm": bericht.spaltfehler_max_mm,
        "punkte_gesamt": bericht.punkte_gesamt,
        "meldungen": bericht.meldungen,
        "elemente": [
            {
                "nummer": e.nummer, "name": e.name, "punkte": e.punkte,
                "abweichung_max_mm": e.abweichung_max_mm,
                "abweichung_rms_mm": e.abweichung_rms_mm,
                "luecke_max_mm": e.luecke_max_mm,
                "sehne_soll_mm": e.sehne_soll_mm, "sehne_ist_mm": e.sehne_ist_mm,
                "nase_soll_mm": list(e.nase_soll_mm),
                "nase_ist_mm": list(e.nase_ist_mm),
            }
            for e in bericht.elemente
        ],
        "spalte_soll_mm": bericht.spalte_soll_mm,
        "spalte_ist_mm": bericht.spalte_ist_mm,
        "hoehe": bericht.hoehe,
    }
    json_pfad = ordner / "abgleich.json"
    json_pfad.write_text(json.dumps(daten, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    return [text, json_pfad]
