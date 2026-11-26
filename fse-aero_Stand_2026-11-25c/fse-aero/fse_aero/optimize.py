"""
Genetischer Algorithmus - die Anordnung sucht sich selbst.

Idee
----
Ein Entwurf wird behandelt wie ein Lebewesen mit einem Erbgut aus Zahlen.
Es entsteht eine ganze Population davon; jeder Einzelne wird bewertet, die
besseren pflanzen sich fort, ihr Erbgut wird gemischt und zufaellig mutiert.
Ueber viele Generationen wandert die Population in Richtung guter Entwuerfe,
ohne dass jemand vorher wissen muss, wie der beste Fluegel aussieht.

Das Erbgut
----------
Je Element 17 Zahlen:

    12  Formparameter der Profil-DNA
     1  Hinterkantendicke (Parameter 13)
     1  Sehnenlaenge   beim Hauptelement in mm, sonst in Prozent davon
     1  Anstellwinkel  in Grad
     1  Overlap        in mm (seit 16.11.2026, vorher Anteil der eigenen Sehne)
     1  Slot Gap       in mm (ebenso)

Bei drei Elementen sind das 51 Plaetze, davon 49 wirksam: Das Hauptelement
hat keinen Vorgaenger und damit weder Overlap noch Spalt.

Relativ und absolut
-------------------
Die Sehnen sind relativ: das Hauptelement in mm, die uebrigen als Prozentsatz
davon - so waechst der Fluegel im selben Verhaeltnis mit.

Overlap und Slot Gap sind seit 16.11.2026 ABSOLUT in mm (Phi: "bei der
Optimierung eher absolut arbeiten"; vorher Anteil der eigenen Sehne). Der
Spalt hat eine feste Fertigungsgrenze in mm, und die Basis-Sim vernetzt ihn
in mm - eine Grenze in mm laesst sich direkt pruefen und mit Phis Bereichen
(Spalt 5 bis 30 mm, Overlap bis 50 mm) vergleichen.

Die Bremse
----------
Reibungsfrei gibt es kein Abreissen. Ohne Grenzen wuerde der Algorithmus
deshalb stur immer mehr Anstellwinkel nehmen und am Ende einen Fluegel
liefern, der in Wirklichkeit laengst abgerissen ist - er wuerde nicht den
Fluegel optimieren, sondern die Schwaechen des Modells. Vier Grenzen
verhindern das:

    Bauraum           alles muss hineinpassen
    Mindestspalt      zwei CFK-Schalen brauchen Abstand
    Durchdringung     Elemente duerfen sich nicht schneiden
    Druckrueckgewinn  siehe unten - die eigentlich wichtige

Der Druckrueckgewinn ist der Anteil des Weges von der Saugspitze zurueck auf
Umgebungsdruck, den die Stroemung bis zur Hinterkante schafft:

    rueckgewinn = (cp_Hinterkante - cp_min) / (1 - cp_min)

Oberhalb von etwa 0,88 reisst eine turbulente Grenzschicht ueblicherweise ab.
Das ist eine Auslegungsfaustregel, kein Naturgesetz - sie ist der Platzhalter
fuer das, was spaeter CFD sauber beantwortet. Aber sie ist die einzige Bremse,
die ohne Reynoldszahl zu haben ist, und sie greift genau dort, wo es noetig ist.

Die Zielgroesse
---------------
Bewertet wird ueber mehrere Fahrhoehen: eingefedert, Nennlage, ausgefedert.
In die Guete geht der mittlere Abtrieb ein, abzueglich der Schwankung. Ein
Frontfluegel, der bei Nennhoehe glaenzt und beim Bremsen zusammenbricht,
macht das Auto beim Einlenken unberechenbar.

Ergebnis
--------
Nicht ein Sieger, sondern eine Auswahlliste deutlich verschiedener Kandidaten
fuer die Simulation. Ein reibungsfreies Verfahren darf vorschlagen, nicht
bestimmen.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import aero, wing
from .parametrization import ProfileDNA

# Anzahl Gene je Element: 12 Formparameter + Hinterkante + 4 Lagegroessen
GENE_JE_ELEMENT = 17


# ----------------------------------------------------------------------
# Vorgaben
# ----------------------------------------------------------------------


@dataclass
class Grenzen:
    """Was ein Kandidat einhalten muss, damit er ueberhaupt zaehlt."""

    min_spalt_mm: float = wing.MIN_SLOT_MM
    # Eintritt / Austritt des Schlitzes mindestens so viel (0 = nicht pruefen).
    min_verengung: float = wing.MIN_VERENGUNG
    max_rueckgewinn: float = 0.88      # Faustregel turbulente Ablosung
    # Bauraumgrenzen (Laenge, Bauhoehe). In der Schleife seit November 2026
    # eingeschaltet; hier fuer den Befehl "optimieren" weiter aus.
    bauraum_pruefen: bool = False
    # V12 Kantenradien nach T 2.4.1 (23.11.2026), 0 = aus: Nasenradius des
    # vordersten Elements, Mindestdicke der runden Hinterkante des letzten.
    nase_min_mm: float = 0.0
    hinterkante_min_mm: float = 0.0
    max_winkel_grad: float = 60.0
    min_winkel_grad: float = -10.0
    # Sehnenlaenge des Hauptelements, in Millimetern. Das ist die einzige
    # absolute Laenge im ganzen Erbgut - alles andere haengt daran.
    haupt_sehne_min_mm: float = 60.0
    haupt_sehne_max_mm: float = 900.0
    # Sehnenlaenge der uebrigen Elemente, in Prozent vom Hauptelement.
    # So bleibt die Anordnung skalierbar: Wird das Hauptelement groesser,
    # wachsen Flaps und Slats im selben Verhaeltnis mit.
    verhaeltnis_min_prozent: float = 10.0
    # Hoechstens wenig groesser als das Hauptelement: Bei Mehrelement-Fluegeln
    # ist das Main das groesste Element (Marco, 18.11.2026: 100 %). Am 19.11. auf
    # 110 % gelockert, weil der beste Fluegel aus DD-Lauf v2 einen Flap mit 105 %
    # hatte. Bis 18a waren 150 % erlaubt.
    verhaeltnis_max_prozent: float = 110.0
    # Slats (vor dem Main) sind kleine Vorfluegel - hoechstens die Haelfte des
    # Mains (19.11.2026, erster Test mit Slat). Ohne eigene Grenze haette ein
    # "Slat" so gross wie das Hauptelement werden duerfen.
    slat_max_prozent: float = 50.0
    # Overlap und Slot Gap ABSOLUT in Millimetern (Phi, 16.11.2026: "bei der
    # Optimierung eher absolut arbeiten"; bis 15a Anteil der eigenen Sehne).
    # Overlap nicht negativ (Entscheidung 15.11.2026, Phi bestaetigt "eher
    # positiver Overlap"): Die Nase des Flaps muss sich ueber die Hinterkante
    # des Vorgaengers schieben, sonst entsteht kein Schlitz, sondern eine offene
    # Luecke (G03-K03: -4,7 und -5,2 mm) - die fiele ohnehin durch die
    # Verengungs-Pruefung. Obergrenze 50 mm wie Phis Beispiel (-50 bis +50).
    # Spalt: 3 mm (Fertigung, = min_spalt_mm) bis 30 mm (Phi: 5 bis 30 mm).
    overlap_von_mm: float = 0.0
    overlap_bis_mm: float = 50.0
    spalt_von_mm: float = wing.MIN_SLOT_MM
    spalt_bis_mm: float = 30.0
    # Winkel RELATIV zum Nachbarn (Entscheidung Marco, 19.11.2026): Das
    # Hauptelement hat seinen eigenen Winkel, jeder Flap steht um 5 bis 35 Grad
    # steiler als das Element davor, ein Slat um -35 bis +5 Grad gegenueber dem
    # Element dahinter. So ist jeder Zufallsentwurf eine Kaskade. Absolut
    # (False, bis 19.11.) durfte jedes Element zwischen min_winkel_grad und
    # max_winkel_grad stehen - auch ein Flap flacher als das Hauptelement.
    winkel_relativ: bool = False
    haupt_winkel_min_grad: float = -5.0
    haupt_winkel_max_grad: float = 20.0
    flap_winkel_min_grad: float = 5.0
    flap_winkel_max_grad: float = 35.0
    slat_winkel_min_grad: float = -35.0
    slat_winkel_max_grad: float = 5.0


@dataclass
class Ziel:
    """Wonach bewertet wird."""

    # Fahrhoehenaenderungen gegenueber der Nennlage, in Millimetern.
    # Standard ist eine einzige Lage: Der Bodenabstand gehoert nicht mehr in
    # dieses Werkzeug, der Bodeneffekt wird in der Simulation aufgesetzt.
    fahrhoehen_mm: tuple[float, ...] = (0.0,)
    # Wie stark die Schwankung ueber die Fahrhoehen bestraft wird.
    # 0 = nur mittlerer Abtrieb zaehlt, 1 = Schwankung zieht voll ab.
    empfindlichkeit: float = 1.0
    bodeneffekt: bool = False
    panels_je_seite: int = 50


@dataclass
class Einstellungen:
    """Wie der Algorithmus laeuft."""

    population: int = 60
    generationen: int = 80
    elite: int = 3                     # unveraendert uebernommene Beste
    turniergroesse: int = 3
    kreuzungsrate: float = 0.9
    mutationsrate: float = 0.0         # 0 = automatisch 1/Genzahl
    mutationsweite: float = 0.12       # Anteil der jeweiligen Genspanne
    geduld: int = 25                   # Abbruch nach so vielen Generationen ohne Fortschritt
    zufallszahl: int = 0
    startstreuung: float = 0.35        # wie weit die Startpopulation vom Saatgut abweicht


# ----------------------------------------------------------------------
# Erbgut
# ----------------------------------------------------------------------


@dataclass
class Erbgut:
    """Uebersetzt zwischen Zahlenvektor und Fluegelanordnung."""

    dna: ProfileDNA
    space: wing.BuildSpace
    anzahl: int
    main_index: int
    grenzen: Grenzen = field(default_factory=Grenzen)
    inverted: bool = True
    seiten: tuple[str, ...] = ()       # feste Seitenwahl je Element
    namen: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.seiten:
            self.seiten = tuple("auto" for _ in range(self.anzahl))
        if not self.namen:
            self.namen = tuple(f"Element {i + 1}" for i in range(self.anzahl))

    @property
    def laenge(self) -> int:
        return self.anzahl * GENE_JE_ELEMENT

    def bereiche(self) -> tuple[np.ndarray, np.ndarray]:
        """Untere und obere Grenze jedes Gens.

        Zwei Besonderheiten stecken darin:

        Der Sehnen-Platz bedeutet je nach Element etwas anderes. Beim
        Hauptelement steht dort die Sehnenlaenge in Millimetern, bei allen
        uebrigen ihr Verhaeltnis dazu in Prozent. Damit haengt die ganze
        Anordnung an einer einzigen absoluten Laenge und bleibt skalierbar.

        Das Hauptelement hat keinen Vorgaenger, also auch keinen Overlap und
        keinen Spalt. Diese beiden Plaetze bekommen eine Spanne von null -
        sie bleiben stehen, wo sie sind, und die Mutation kann sie nicht
        bewegen. Von den 17 Plaetzen je Element sind beim Hauptelement also
        nur 15 wirksam.
        """
        g = self.grenzen
        unten, oben = [], []
        for i in range(self.anzahl):
            for low, high in self.dna.latent_bounds:
                unten.append(float(low))
                oben.append(float(high))
            unten.append(float(self.dna.te_bounds[0]))
            oben.append(float(self.dna.te_bounds[1]))

            if i == self.main_index:
                unten.append(g.haupt_sehne_min_mm)
                oben.append(g.haupt_sehne_max_mm)
            else:
                unten.append(g.verhaeltnis_min_prozent)
                oben.append(g.slat_max_prozent if i < self.main_index
                            else g.verhaeltnis_max_prozent)

            if not g.winkel_relativ:
                unten.append(g.min_winkel_grad)
                oben.append(g.max_winkel_grad)
            elif i == self.main_index:
                unten.append(g.haupt_winkel_min_grad)
                oben.append(g.haupt_winkel_max_grad)
            elif i > self.main_index:
                unten.append(g.flap_winkel_min_grad)
                oben.append(g.flap_winkel_max_grad)
            else:
                unten.append(g.slat_winkel_min_grad)
                oben.append(g.slat_winkel_max_grad)

            if i == self.main_index:
                unten += [0.0, 0.0]
                oben += [0.0, 0.0]
            else:
                unten += [g.overlap_von_mm, g.spalt_von_mm]
                oben += [g.overlap_bis_mm, g.spalt_bis_mm]
        return np.array(unten), np.array(oben)

    @property
    def wirksame_parameter(self) -> int:
        """Wie viele Zahlen wirklich etwas veraendern.

        Das Hauptelement hat weder Overlap noch Spalt - diese zwei Plaetze
        sind tot. Bei drei Elementen bleiben also 3 x 17 - 2 = 49 wirksame
        Parameter: 39 Formparameter, 3 Anstellwinkel, 1 Sehnenlaenge,
        2 Verhaeltnisse und 4 Lagegroessen.
        """
        return self.anzahl * GENE_JE_ELEMENT - 2

    def zu_elementen(self, genom: np.ndarray) -> list[wing.Element]:
        """Aus dem Zahlenvektor die Elemente bauen."""
        n_shape = self.dna.n_modes
        hoehe = self.space.floor_mm       # gemeinsamer Bezug, kein Bodenabstand

        # Zuerst die Sehne des Hauptelements - alle anderen haengen daran.
        haupt_sehne = max(float(
            genom[self.main_index * GENE_JE_ELEMENT + n_shape + 1]), 20.0)

        winkel = self.absolute_winkel(genom)
        elemente = []
        for i in range(self.anzahl):
            teil = genom[i * GENE_JE_ELEMENT:(i + 1) * GENE_JE_ELEMENT]
            parameter = np.array(teil[:n_shape + 1], dtype=float)
            if i == self.main_index:
                sehne = haupt_sehne
            else:
                sehne = haupt_sehne * float(teil[n_shape + 1]) / 100.0
            sehne = max(sehne, 20.0)
            elemente.append(wing.Element(
                parameters=parameter,
                chord_mm=sehne,
                angle_deg=float(winkel[i]),
                height_mm=hoehe,
                overlap_mm=float(teil[n_shape + 3]),
                gap_mm=max(float(teil[n_shape + 4]), 0.5),
                side=self.seiten[i],
                name=self.namen[i],
                # V12: Nase vorn, Hinterkante hinten - nur die freien Kanten
                nase_min_mm=float(getattr(self.grenzen, "nase_min_mm", 0.0))
                if i == 0 else 0.0,
                hinterkante_min_mm=float(getattr(self.grenzen, "hinterkante_min_mm", 0.0))
                if i == self.anzahl - 1 else 0.0,
            ))
        return elemente

    def winkel_gen(self, i: int) -> int:
        """Platz des Winkel-Gens von Element i im Erbgut."""
        return i * GENE_JE_ELEMENT + self.dna.n_modes + 2

    def absolute_winkel(self, genom: np.ndarray) -> list[float]:
        """Anstellwinkel jedes Elements in Grad, wie wing.Element.angle_deg.

        Absolut (bis 19.11.2026) steht er direkt im Gen. Relativ steht dort
        beim Hauptelement sein eigener Winkel, bei einem Flap der Zuwachs
        gegenueber dem Element davor und bei einem Slat der gegenueber dem
        Element dahinter (Richtung Hauptelement)."""
        gene = [float(genom[self.winkel_gen(i)]) for i in range(self.anzahl)]
        if not self.grenzen.winkel_relativ:
            return gene
        absolut = list(gene)
        m = self.main_index
        for i in range(m + 1, self.anzahl):
            absolut[i] = absolut[i - 1] + gene[i]
        for i in range(m - 1, -1, -1):
            absolut[i] = absolut[i + 1] + gene[i]
        return absolut

    def von_elementen(self, elemente: list[wing.Element]) -> np.ndarray:
        """Der umgekehrte Weg - eine bestehende Anordnung als Erbgut."""
        haupt_sehne = max(float(elemente[self.main_index].chord_mm), 1e-6)
        m = self.main_index
        rel = self.grenzen.winkel_relativ

        def winkel(i: int) -> float:
            a = float(elemente[i].angle_deg)
            if not rel or i == m:
                return a
            nachbar = elemente[i - 1] if i > m else elemente[i + 1]
            return a - float(nachbar.angle_deg)

        genom = []
        for i, element in enumerate(elemente):
            genom.extend(float(v) for v in element.parameters)
            if i == self.main_index:
                genom.append(float(element.chord_mm))
                genom.append(winkel(i))
                genom += [0.0, 0.0]          # kein Vorgaenger, keine Lage
            else:
                genom.append(100.0 * float(element.chord_mm) / haupt_sehne)
                genom.append(winkel(i))
                genom.append(float(element.overlap_mm))
                genom.append(float(element.gap_mm))
        unten, oben = self.bereiche()
        return np.clip(np.array(genom, dtype=float), unten, oben)


# ----------------------------------------------------------------------
# Bewertung
# ----------------------------------------------------------------------


@dataclass
class Bewertung:
    """Alles, was ueber einen Kandidaten bekannt ist."""

    genom: np.ndarray = field(repr=False)
    guete: float = -1e9
    cz_mittel: float = 0.0
    cz_nenn: float = 0.0
    cz_schwankung: float = 0.0
    cp_min: float = 0.0
    rueckgewinn: float = 0.0
    druckpunkt_mm: float = 0.0
    gesamttiefe_mm: float = 0.0
    spalte_mm: tuple[float, ...] = ()
    strafen: dict = field(default_factory=dict)
    zulaessig: bool = False
    grund: str = ""
    # Nummer des Kandidaten in seiner Generation. Nur die Schleife fuellt
    # sie - sie braucht sie, um spaeter sagen zu koennen, aus welchen
    # Eltern ein Kind entstanden ist. Beim Lauf in einem Rutsch
    # (optimiere()) gibt es keine Ordner und damit auch keine Nummern.
    nummer: int = 0

    @property
    def verstoss(self) -> float:
        return float(sum(self.strafen.values()))

    @property
    def rang(self) -> tuple[int, float]:
        """Sortierschluessel - zulaessig schlaegt unzulaessig, immer.

        Strafpunkte einfach von der Guete abzuziehen waere ein Handel: Der
        Algorithmus duerfte dann den Bauraum verlassen, solange er dafuer
        genug Abtrieb bekommt. Und genau das tut er auch - er optimiert ohne
        mit der Wimper zu zucken das Regelwerk statt den Fluegel. Deshalb
        zwei getrennte Ebenen: Unter allen Zulaessigen gewinnt der mit der
        besten Guete, unter allen Unzulaessigen der mit dem kleinsten
        Verstoss, und jeder Zulaessige schlaegt jeden Unzulaessigen.
        """
        if self.zulaessig:
            return (1, self.guete)
        return (0, -self.verstoss)


def gen_bezeichnung(erbgut: "Erbgut", index: int) -> tuple[str, str, str]:
    """Aus einer Gen-Nummer wird ein Name, den ein Mensch lesen kann.

    Das Erbgut ist eine lange Zahlenreihe - 17 Plaetze je Element. Welcher
    Platz was bedeutet, steht sonst nur in bereiche() und zu_elementen().
    Wer spaeter nachsehen will, warum ein Kind anders aussieht als seine
    Eltern, braucht aber Klartext und nicht "Gen 23".

    Rueckgabe: (Elementname, Groesse, Einheit)
    """
    je = GENE_JE_ELEMENT
    element = index // je
    platz = index % je
    name = (erbgut.namen[element] if element < len(erbgut.namen)
            else f"Element {element + 1}")
    n_form = erbgut.dna.n_modes

    if platz < n_form:
        return name, erbgut.dna.parameter_names[platz], ""
    if platz == n_form:
        return name, "Hinterkantendicke", "Anteil Sehne"
    if platz == n_form + 1:
        if element == erbgut.main_index:
            return name, "Sehnenlaenge", "mm"
        return name, "Sehne vom Hauptelement", "%"
    if platz == n_form + 2:
        if erbgut.grenzen.winkel_relativ and element != erbgut.main_index:
            if element > erbgut.main_index:
                return name, "Winkel zum Vorgaenger", "Grad"
            return name, "Winkel zum Nachfolger", "Grad"
        return name, "Anstellwinkel", "Grad"
    if platz == n_form + 3:
        return name, "Overlap", "mm"
    return name, "Slot Gap", "mm"


def _rueckgewinn(body: aero.BodyResult) -> float:
    """Anteil des Druckrueckgewinns von der Saugspitze bis zur Hinterkante.

    Aufgetragen in der kanonischen Form: 0 an der Saugspitze, 1 im
    Staupunkt. Je naeher der Wert an 1, desto mehr muss die Grenzschicht
    gegen den Druck ankaempfen - und desto wahrscheinlicher reisst sie ab.
    """
    cp_min = float(body.cp.min())
    if cp_min >= 0.0:
        return 0.0
    # Hinterkante: die beiden Panels am Anfang und Ende des Umlaufs.
    cp_te = 0.5 * (float(body.cp[0]) + float(body.cp[-1]))
    return float((cp_te - cp_min) / (1.0 - cp_min))


def bewerte(genom: np.ndarray, erbgut: Erbgut, ziel: Ziel,
            grenzen: Grenzen | None = None) -> Bewertung:
    """Rechnet einen Kandidaten durch und bildet seine Guete.

    Unzulaessige Kandidaten werden nicht einfach verworfen, sondern bekommen
    Strafen, die mit der Groesse des Verstosses wachsen. Sonst haette der
    Algorithmus keine Richtung, in die er sich zurueckarbeiten kann - alles
    Unzulaessige waere gleich schlecht, und die Suche liefe blind.
    """
    grenzen = grenzen or erbgut.grenzen
    unten, oben = erbgut.bereiche()
    genom = np.clip(np.asarray(genom, dtype=float), unten, oben)
    ergebnis = Bewertung(genom=genom)

    elemente = erbgut.zu_elementen(genom)
    basis_hoehe = elemente[0].height_mm

    cz_werte: list[float] = []
    cp_min = 0.0
    schlimmster_rueckgewinn = 0.0
    strafen: dict[str, float] = {}

    for n, versatz in enumerate(ziel.fahrhoehen_mm):
        for element in elemente:
            element.height_mm = basis_hoehe + versatz
        try:
            platziert = wing.assemble(erbgut.dna, elemente, erbgut.inverted,
                                      erbgut.main_index)
        except (ValueError, np.linalg.LinAlgError) as fehler:
            ergebnis.grund = f"Anordnung nicht baubar ({fehler})"
            ergebnis.strafen = {"unbaubar": 1e3}
            return ergebnis

        # Geometrische Grenzen nur in der Nennlage pruefen - eingefedert darf
        # der Fluegel dem Boden naeher kommen, das ist ja der Sinn der Sache.
        if versatz == 0.0:
            ergebnis.spalte_mm = tuple(
                float(wing.slot_gap(a, b)[0]) for a, b in zip(platziert, platziert[1:]))
            punkte = np.vstack([p.contour for p in platziert])
            ergebnis.gesamttiefe_mm = float(punkte[:, 0].max() - punkte[:, 0].min())

            if grenzen.bauraum_pruefen:
                # Gesamtlaenge von vorderster bis hinterster Stelle, Slat
                # eingeschlossen, und Gesamthoehe.
                ueberstand = max(0.0, float(np.ptp(punkte[:, 0])) - erbgut.space.depth_mm)
                ueberstand += max(
                    0.0, float(np.ptp(punkte[:, 1])) - erbgut.space.height_mm)
                if ueberstand > 0.0:
                    strafen["bauraum"] = 0.02 * ueberstand

            for (a, b), gap in zip(zip(platziert, platziert[1:]), ergebnis.spalte_mm):
                if gap < 1e-6:
                    strafen["durchdringung"] = strafen.get("durchdringung", 0.0) + 5.0
                elif gap < grenzen.min_spalt_mm:
                    strafen["spalt"] = (strafen.get("spalt", 0.0)
                                        + 0.5 * (grenzen.min_spalt_mm - gap))
                elif grenzen.min_verengung > 0.0:
                    eintritt, austritt = wing.slot_verengung(a, b)
                    fehlt = grenzen.min_verengung - eintritt / max(austritt, 1e-6)
                    if fehlt > 0.0:
                        strafen["schlitz"] = strafen.get("schlitz", 0.0) + fehlt

        if strafen.get("durchdringung"):
            # Durchdringende Elemente lassen sich nicht sinnvoll durchstroemen.
            ergebnis.strafen = strafen
            ergebnis.grund = "Elemente durchdringen sich"
            return ergebnis

        try:
            stroemung = aero.solve(platziert, ground=ziel.bodeneffekt,
                                   panels_per_side=ziel.panels_je_seite)
        except aero.GeometryError as fehler:
            # Keine brauchbare Geometrie - und zwar unabhaengig davon, welche
            # Zahl das Gleichungssystem formal ausgespuckt haette.
            ergebnis.strafen = {"geometrie": 100.0}
            ergebnis.grund = str(fehler)
            return ergebnis
        except np.linalg.LinAlgError:
            ergebnis.strafen = {"unloesbar": 1e3}
            ergebnis.grund = "Stroemung nicht loesbar"
            return ergebnis

        cz_werte.append(float(stroemung.c_abtrieb))
        cp_min = min(cp_min, float(stroemung.cp_min))
        schlimmster_rueckgewinn = max(
            schlimmster_rueckgewinn,
            max(_rueckgewinn(b) for b in stroemung.bodies))
        if versatz == 0.0:
            ergebnis.druckpunkt_mm = float(stroemung.druckpunkt_mm)
            ergebnis.cz_nenn = float(stroemung.c_abtrieb)

    for element in elemente:
        element.height_mm = basis_hoehe

    if schlimmster_rueckgewinn > grenzen.max_rueckgewinn:
        # Quadratisch, damit knapp darueber noch verhandelbar ist und weit
        # darueber deutlich weh tut.
        ueber = schlimmster_rueckgewinn - grenzen.max_rueckgewinn
        strafen["druckrueckgewinn"] = 40.0 * ueber * ueber

    cz = np.array(cz_werte)
    ergebnis.cz_mittel = float(cz.mean())
    ergebnis.cz_schwankung = float(cz.max() - cz.min())
    ergebnis.cp_min = cp_min
    ergebnis.rueckgewinn = schlimmster_rueckgewinn
    ergebnis.strafen = strafen
    ergebnis.zulaessig = not strafen
    ergebnis.guete = (ergebnis.cz_mittel
                      - ziel.empfindlichkeit * ergebnis.cz_schwankung)
    if not ergebnis.zulaessig:
        ergebnis.grund = ", ".join(sorted(strafen))
    return ergebnis


# ----------------------------------------------------------------------
# Der Algorithmus
# ----------------------------------------------------------------------


@dataclass
class Verlauf:
    """Was in jeder Generation passiert ist - fuer Diagramm und Nachweis."""

    beste: list[float] = field(default_factory=list)
    mittel: list[float] = field(default_factory=list)
    zulaessige: list[int] = field(default_factory=list)
    bester_cz: list[float] = field(default_factory=list)


@dataclass
class Ergebnis:
    bester: Bewertung
    auswahl: list[Bewertung]
    verlauf: Verlauf
    erbgut: Erbgut
    ziel: Ziel
    einstellungen: Einstellungen
    generationen: int = 0
    dauer_s: float = 0.0
    bewertungen: int = 0
    front: list[Bewertung] = field(default_factory=list)


def _turnier(bewertungen: list[Bewertung], rng, groesse: int) -> Bewertung:
    """Zufaellig einige auswaehlen, der Beste davon wird Elternteil.

    Nicht einfach die Besten nehmen: Das wuerde die Vielfalt in wenigen
    Generationen abtoeten und die Suche in der erstbesten Delle festfahren.
    """
    kandidaten = rng.choice(len(bewertungen), size=groesse, replace=False)
    return max((bewertungen[i] for i in kandidaten), key=lambda b: b.rang)


def _kreuzen(a: np.ndarray, b: np.ndarray, rng, alpha: float = 0.4) -> np.ndarray:
    """Mischung zweier Eltern (BLX-alpha).

    Je Gen wird nicht nur zwischen den Elternwerten gewuerfelt, sondern in
    einem etwas groesseren Bereich darum herum. Ohne dieses Ueberschiessen
    koennte die Population ihren Wertebereich nur schrumpfen, nie erweitern.
    """
    tief, hoch = np.minimum(a, b), np.maximum(a, b)
    spanne = hoch - tief
    return rng.uniform(tief - alpha * spanne, hoch + alpha * spanne)


def _mutieren(genom: np.ndarray, unten: np.ndarray, oben: np.ndarray,
              rate: float, weite: float, rng) -> np.ndarray:
    treffer = rng.random(len(genom)) < rate
    if not np.any(treffer):
        return genom
    schritt = rng.normal(0.0, weite * (oben - unten))
    return np.where(treffer, genom + schritt, genom)


def _abstand(a: Bewertung, b: Bewertung, spanne: np.ndarray) -> float:
    """Wie verschieden sind zwei Kandidaten? Normiert auf die Genspannen."""
    return float(np.linalg.norm((a.genom - b.genom) / spanne)) / np.sqrt(len(spanne))


def _front_erweitern(front: list[Bewertung], neu: Bewertung) -> list[Bewertung]:
    """Pflegt die Grenzlinie der besten Kompromisse (Pareto-Front).

    Die Frage "welcher Entwurf ist der beste?" hat hier keine einzige
    Antwort. Mehr Abtrieb bekommt man fast immer mit einer schaerferen
    Saugspitze - und damit mit mehr Ablosegefahr. Beides zugleich zu
    verbessern geht nur bis zu einer Grenze; auf dieser Grenze liegen die
    Entwuerfe, bei denen mehr Abtrieb zwangslaeufig mehr Risiko bedeutet.

    Genau diese Grenzlinie ist das, was man in die Simulation schickt: Dort
    entscheidet sich, wie viel Risiko die Stroemung wirklich vertraegt.
    Aufgenommen wird also, wer von keinem anderen in BEIDEN Groessen
    geschlagen wird.
    """
    if not neu.zulaessig:
        return front
    for vorhanden in front:
        if (vorhanden.cz_mittel >= neu.cz_mittel
                and vorhanden.rueckgewinn <= neu.rueckgewinn):
            return front                       # wird bereits uebertroffen
    front = [v for v in front
             if not (neu.cz_mittel >= v.cz_mittel
                     and neu.rueckgewinn <= v.rueckgewinn)]
    front.append(neu)
    return front


def _auswaehlen(front: list[Bewertung], bester: Bewertung, anzahl: int,
                spanne: np.ndarray) -> list[Bewertung]:
    """Waehlt aus der Grenzlinie eine handliche, gut gestreute Auswahl.

    Fuenf fast gleiche Entwuerfe in die Simulation zu schicken waere
    verschenkte Rechenzeit. Deshalb wird die Front nach Abtrieb sortiert und
    gleichmaessig abgegriffen - vom zahmsten bis zum schaerfsten.
    """
    kandidaten = sorted(front, key=lambda b: b.cz_mittel)
    auswahl: list[Bewertung] = []
    if bester.zulaessig:
        auswahl.append(bester)
    if not kandidaten:
        return auswahl or [bester]

    stellen = np.linspace(0, len(kandidaten) - 1, max(anzahl, 1))
    for stelle in stellen:
        kandidat = kandidaten[int(round(stelle))]
        if all(_abstand(kandidat, vorhanden, spanne) > 0.02 for vorhanden in auswahl):
            auswahl.append(kandidat)
    return sorted(auswahl, key=lambda b: b.cz_mittel, reverse=True)[:anzahl]


def optimiere(dna: ProfileDNA, space: wing.BuildSpace, anzahl: int = 3,
              slats: int = 0, inverted: bool = True,
              ziel: Ziel | None = None, grenzen: Grenzen | None = None,
              einstellungen: Einstellungen | None = None,
              saat: list[wing.Element] | None = None,
              bericht: Callable[[int, Verlauf, Bewertung], None] | None = None,
              auswahl_groesse: int = 5) -> Ergebnis:
    """Fuehrt den Lauf durch und liefert Bester, Auswahlliste und Verlauf."""
    ziel = ziel or Ziel()
    grenzen = grenzen or Grenzen()
    einstellungen = einstellungen or Einstellungen()
    rng = np.random.default_rng(einstellungen.zufallszahl)

    if saat is None:
        saat, main_index = wing.default_wing(dna, count=anzahl, space=space,
                                             inverted=inverted, slats=slats)
    else:
        main_index = max(0, min(slats, len(saat) - 1))

    namen = tuple(e.name for e in saat)
    seiten = tuple(getattr(e, "side", "auto") for e in saat)
    erbgut = Erbgut(dna=dna, space=space, anzahl=len(saat), main_index=main_index,
                    grenzen=grenzen, inverted=inverted, seiten=seiten, namen=namen)

    unten, oben = erbgut.bereiche()
    spanne = np.maximum(oben - unten, 1e-9)
    rate = einstellungen.mutationsrate or (1.0 / erbgut.laenge)

    # Startpopulation: einmal das Saatgut unveraendert, der Rest darum
    # gestreut. Von einer brauchbaren Anordnung aus zu starten spart dem
    # Algorithmus die ersten zwanzig Generationen, in denen er sonst nur
    # lernen wuerde, ueberhaupt in den Bauraum zu passen.
    start = erbgut.von_elementen(saat)
    # Anstellwinkel und Formparameter der Startanordnung. Die Formparameter
    # gegen null zu ziehen heisst, das Profil Richtung Mittelwertprofil der
    # Datenbank zu schieben - milde Woelbung, milde Saugspitze.
    winkel_gene = [i * GENE_JE_ELEMENT + dna.n_modes + 2 for i in range(erbgut.anzahl)]
    form_gene = [i * GENE_JE_ELEMENT + k
                 for i in range(erbgut.anzahl) for k in range(dna.n_modes)]

    # Die Startanordnung ist als Geometrie brauchbar, verletzt aber meist die
    # Ablosegrenze - sie wurde ja nie stroemungsmechanisch ausgelegt. Waere
    # die ganze Startpopulation unzulaessig, muesste der Algorithmus erst
    # blind suchen, bis er zufaellig auf einen zulaessigen Entwurf stolpert.
    # Deshalb werden Anstellwinkel UND Woelbung ueber die Startpopulation
    # hinweg aufgefaechert, von sehr zahm bis etwas schaerfer als das Saatgut.
    # Nur am Winkel zu drehen genuegt nicht: Ein stark gewoelbtes Profil hat
    # auch bei null Grad eine tiefe Saugspitze. Mit beidem liegt die Grenze
    # zwischen zulaessig und unzulaessig von Anfang an mitten in der
    # Population - und genau dort steht das Optimum.
    # Dazu ein rauschfreier Anker: Mittelwertprofil bei null Grad. Der taugt
    # aerodynamisch nichts, ist aber mit Sicherheit zulaessig - und damit der
    # Punkt, von dem aus sich die Rangfolge hocharbeiten kann. Ohne ihn haengt
    # es vom Zufall ab, ob die erste Generation ueberhaupt einen zulaessigen
    # Entwurf enthaelt, und bei kleiner Population geht das oft schief.
    anker = start.copy()
    anker[winkel_gene] = 0.0
    anker[form_gene] = 0.0

    population = [start.copy(), np.clip(anker, unten, oben)]
    faktoren = np.linspace(0.0, 1.15, max(einstellungen.population - 2, 1))
    for faktor in faktoren:
        streuung = einstellungen.startstreuung * spanne
        kandidat = start + rng.normal(0.0, streuung)
        kandidat[winkel_gene] = start[winkel_gene] * faktor
        kandidat[form_gene] = start[form_gene] * faktor
        population.append(np.clip(kandidat, unten, oben))
    population = population[:einstellungen.population]

    verlauf = Verlauf()
    front: list[Bewertung] = []
    bester = bewerte(start, erbgut, ziel, grenzen)
    front = _front_erweitern(front, bester)
    seit_fortschritt = 0
    zaehler = 0
    begonnen = time.perf_counter()
    letzte_generation = 0

    for generation in range(1, einstellungen.generationen + 1):
        bewertungen = [bewerte(g, erbgut, ziel, grenzen) for g in population]
        zaehler += len(bewertungen)
        for kandidat in bewertungen:
            front = _front_erweitern(front, kandidat)
        bewertungen.sort(key=lambda b: b.rang, reverse=True)

        verlauf.beste.append(bewertungen[0].guete if bewertungen[0].zulaessig
                             else float("nan"))
        zulaessige = [b.guete for b in bewertungen if b.zulaessig]
        verlauf.mittel.append(float(np.mean(zulaessige)) if zulaessige else float("nan"))
        verlauf.zulaessige.append(sum(1 for b in bewertungen if b.zulaessig))
        verlauf.bester_cz.append(bewertungen[0].cz_nenn)

        if bewertungen[0].rang > bester.rang:
            bester = bewertungen[0]
            seit_fortschritt = 0
        else:
            seit_fortschritt += 1

        if bericht is not None:
            bericht(generation, verlauf, bewertungen[0])

        letzte_generation = generation
        if seit_fortschritt >= einstellungen.geduld:
            break
        if generation == einstellungen.generationen:
            break

        # Naechste Generation: Elite unveraendert, Rest aus Kreuzung und Mutation
        naechste = [b.genom.copy() for b in bewertungen[:einstellungen.elite]]
        while len(naechste) < einstellungen.population:
            eltern_a = _turnier(bewertungen, rng, einstellungen.turniergroesse)
            eltern_b = _turnier(bewertungen, rng, einstellungen.turniergroesse)
            if rng.random() < einstellungen.kreuzungsrate:
                kind = _kreuzen(eltern_a.genom, eltern_b.genom, rng)
            else:
                kind = eltern_a.genom.copy()
            kind = _mutieren(kind, unten, oben, rate,
                             einstellungen.mutationsweite, rng)
            naechste.append(np.clip(kind, unten, oben))
        population = naechste

    # Die Auswahlliste kommt aus der Grenzlinie ueber den ganzen Lauf, nicht
    # aus der letzten Generation. Am Ende aehneln sich dort naemlich alle -
    # der Algorithmus ist ja konvergiert. Die interessanten Alternativen, die
    # etwas weniger Abtrieb fuer deutlich mehr Sicherheitsabstand eintauschen,
    # entstehen unterwegs.
    auswahl = _auswaehlen(front, bester, auswahl_groesse, spanne)

    return Ergebnis(bester=bester, auswahl=auswahl, verlauf=verlauf,
                    erbgut=erbgut, ziel=ziel, einstellungen=einstellungen,
                    generationen=letzte_generation,
                    dauer_s=time.perf_counter() - begonnen, bewertungen=zaehler,
                    front=sorted(front, key=lambda b: b.cz_mittel))


def bericht_zeile(generation: int, verlauf: Verlauf, bester: Bewertung) -> None:
    """Standardausgabe waehrend des Laufs."""
    marke = "   " if bester.zulaessig else " ! "
    print(f"  Gen {generation:3d}{marke}Guete {bester.guete:7.3f}   "
          f"cz {bester.cz_nenn:6.3f}   Schwankung {bester.cz_schwankung:5.3f}   "
          f"cp_min {bester.cp_min:7.2f}   Rueckgewinn {bester.rueckgewinn:5.3f}   "
          f"zulaessig {verlauf.zulaessige[-1]:3d}"
          + (f"   [{bester.grund}]" if bester.grund else ""))
