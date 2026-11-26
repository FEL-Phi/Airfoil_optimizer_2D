"""
Optimierungsschleife mit externer Bewertung - Geometrie raus, Ergebnis rein.

Was sich gegenueber optimize.py aendert
---------------------------------------
Dort bewertet das Panelverfahren jeden Kandidaten selbst, in Millisekunden,
und der Algorithmus laeuft in einem Rutsch durch. Hier bewertet die
Simulation, und die braucht Minuten bis Stunden je Fall. Ein Programm, das
dabei durchlaeuft und wartet, waere das falsche Werkzeug: Es muesste tagelang
offen bleiben, und ein Absturz, ein Neustart oder ein volles Dateisystem
kostet den ganzen Lauf.

Deshalb laeuft es hier andersherum. Das Programm macht genau einen Schritt
und beendet sich:

    1. Ergebnisse der laufenden Generation einlesen  (falls es welche gibt)
    2. daraus die naechste Generation erzeugen
    3. deren Geometrie schreiben
    4. Flagge setzen und beenden

Der ganze Zustand steht dabei in Dateien, nicht im Arbeitsspeicher. Ein Lauf
laesst sich also unterbrechen, auf einen anderen Rechner tragen und
fortsetzen - und man kann jederzeit nachsehen, wo er steht.

Die Flaggen
-----------
Zwischen Python, CAD und Simulation liegen Dateien, keine Aufrufe. Damit
niemand eine Datei liest, die gerade erst halb geschrieben ist, gilt eine
einfache Regel: **Die Nutzdaten werden zuerst geschrieben, die Flagge
zuletzt.** Wer die Flagge sieht, weiss, dass alles davor fertig ist.

    gen_003/kandidat_07/
        profil_1.txt        Geometrie, von hier
        parameter.txt       Lage und Winkel, von hier
        BEREIT              <- Flagge: Geometrie vollstaendig, CAD darf ran
        ERGEBNIS.txt        Zahlen, von der Simulation
        FERTIG              <- Flagge: Ergebnis vollstaendig, Python darf ran

    gen_003/
        ALLE_BEREIT         <- alle Kandidaten der Generation exportiert
        ALLE_FERTIG         <- alle Ergebnisse da (setzt das Bash-Skript)

Das Format von ERGEBNIS.txt
---------------------------
Schluessel und Wert, ein Paar je Zeile. Alles andere wird ignoriert, Zeilen
mit # sind Kommentare:

    status = ok
    abtrieb = 2.431
    widerstand = 0.512

`status` muss `ok` sein, sonst gilt der Kandidat als gescheitert - mit einer
Zeile `grund = ...` dazu, damit man spaeter nachlesen kann, woran es lag.
Welcher Schluessel die Zielgroesse ist, steht in der Laufkonfiguration.

Der Vorfilter
-------------
Bevor ein Kandidat exportiert wird, prueft das Programm, ob seine Geometrie
ueberhaupt ein Koerper ist: Konturen, die sich kreuzen, Elemente, die sich
durchdringen. Solche Faelle liefern in der Simulation nichts - das CAD
scheitert schon am Aufbau. Der Filter kostet Millisekunden.

Das Panelverfahren sortiert dagegen NICHT vor. Es rechnet reibungsfrei und
kann Abtrieb und Druck schaetzen, aber weder Widerstand noch Ablosung -
eine Vorsortierung danach wuerde Entwuerfe verwerfen, die die Simulation nie
zu sehen bekommt. Wer einen schnellen Probelauf ganz ohne CFD fahren will,
schaltet es mit stroemung_vorfiltern=True wieder ein.

Seit November 2026 prueft der Filter auch den Bauraum: Ein Kandidat, der
laenger als bauraum_tiefe_mm ist oder ueber bauraum_oberkante_mm hinausragt,
wird gar nicht erst gerechnet - das spart Star-CCM+-Zeit, denn es gibt nur
eine Lizenz. Abschaltbar mit bauraum_pruefen=False.

Wann ein Lauf aufhoert
----------------------
Aus zwei Gruenden, und der zweite ist der wichtigere:

    1. Das Kontingent ist aufgebraucht - `generationen` erreicht.
    2. Stillstand: Der Beste hat sich ueber `stillstand_generationen`
       Generationen um weniger als `stillstand_schwelle` verbessert.

Der zweite Grund gehoert hierher und nicht nach optimize.py: Dort kostet
eine Generation Millisekunden, hier eine Reihe CFD-Rechnungen auf dem HPC.
Zwanzig Generationen weiterzurechnen, in denen sich nichts mehr bewegt,
kostet Rechenzeit, die andere in der Warteschlange brauchen.

In beiden Faellen schreibt das Programm zum Schluss einen Abschlussordner:
Bericht, Verlaufsdiagramm, Bestenliste und die besten Entwuerfe fertig
exportiert. Siehe Lauf.abschlussbericht().
"""

from __future__ import annotations

import ast
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from . import aero, geometry, optimize, solidworks, wing, winkel
from .dateien import ersetze as ersetze_sicher
from .parametrization import ProfileDNA

FLAGGE_BEREIT = "BEREIT"
FLAGGE_FERTIG = "FERTIG"
FLAGGE_ALLE_BEREIT = "ALLE_BEREIT"
FLAGGE_ALLE_FERTIG = "ALLE_FERTIG"
ERGEBNISDATEI = "ERGEBNIS.txt"
ZUSTANDSDATEI = "lauf.json"
# Anstellwinkel-Sweep: eine Rechnung je Variante, die Konfigurationen
# (Winkel) rechnet das Makro in derselben Sim parallel. Je Winkel eine Zeile
# in sweep.csv neben ERGEBNIS.txt.
SWEEPDATEI = "sweep.csv"
ABSCHLUSSORDNER = "abschluss"

# Wie viele Entwuerfe am Ende auf der Bestenliste stehen. Fuenf, weil mehr
# niemand ansieht und weniger die Wahl zu frueh abnimmt.
BESTENLISTE_GROESSE = 5
# Ab welchem normierten Erbgutabstand zwei Kandidaten als verschieden
# gelten. Darunter waere es derselbe Entwurf zweimal auf der Liste.
MINDESTABSTAND = 0.02


# ----------------------------------------------------------------------
# Konfiguration eines Laufs
# ----------------------------------------------------------------------


@dataclass
class Laufkonfiguration:
    """Alles, was einen Lauf ausmacht - wird als Datei mitgefuehrt."""

    elemente: int = 1
    slats: int = 0
    abtriebsrichtung: bool = True
    population: int = 24
    generationen: int = 40
    elite: int = 2
    turniergroesse: int = 3
    kreuzungsrate: float = 0.9
    mutationsweite: float = 0.12
    zufallszahl: int = 0
    startstreuung: float = 0.35

    # Stillstand: Wann aufhoeren, obwohl noch Generationen uebrig waeren.
    #
    # Eine Generation kostet hier nicht Sekunden, sondern eine Reihe von
    # CFD-Rechnungen auf dem HPC. Weiterzurechnen, wenn sich seit zehn
    # Generationen nichts mehr bewegt, ist verschenkte Rechenzeit fuer alle,
    # die in der Warteschlange dahinter stehen. Der Lauf hoert dann von
    # selbst auf und sagt im Abschlussbericht, warum.
    #
    # stillstand_generationen = 0 schaltet die Abbruchbedingung ab.
    stillstand_generationen: int = 10
    stillstand_schwelle: float = 0.005      # 0,5 % Verbesserung

    # Bauraum in Millimetern (Vorgabe Aero, November 2026):
    #
    #   bauraum_tiefe_mm        groesste Laenge des ganzen Fluegels, von der
    #                           vordersten bis zur hintersten Stelle (Slat
    #                           eingeschlossen)
    #   bauraum_unterkante_mm   tiefster erlaubter Punkt ueber der Strasse
    #                           (Bodenfreiheit)
    #   bauraum_oberkante_mm    hoechster erlaubter Punkt ueber der Strasse
    #
    # Der Fluegel sitzt mit seinem tiefsten Punkt auf bodenabstand_mm (weiter
    # unten). Nach oben bleiben ihm damit oberkante - bodenabstand Millimeter.
    # Laenge 580 mm: Regelwerk 700 mm vor dem Reifen minus 75 mm Abstand
    # (T 2.1.3) = 625. T 2.1.3 gilt nur bei Geradeausstellung der Lenkung, der
    # Lenkeinschlag braucht also keine Regelreserve. 45 mm Reserve bleiben fuer
    # Endplatte, 3D-Form und Einbautoleranz (Marco, 18.11.2026 mittags; davor
    # kurz 550, am 12.11. ebenfalls 580).
    bauraum_tiefe_mm: float = 580.0     # 625 laut Regelwerk, 45 mm Reserve
    bauraum_unterkante_mm: float = 30.0
    bauraum_oberkante_mm: float = 350.0
    # Mindestlaenge des ganzen Fluegels (V1, Entscheidung Marco 23.11.2026):
    # Unser c_L ist auf 1 m^2 bezogen, also c_l mal Laenge in Metern. Ein
    # laengerer Fluegel erreicht dasselbe c_L mit weniger Belastung je Meter
    # Sehne und mehr Abstand zur Abloesung. In Lauf v5 nutzten nur 7 % der
    # Entwuerfe mehr als 570 mm. 0 = keine Untergrenze (alle Laeufe vor dem
    # 23.11. und der eigene GA). Gilt im DD-Weg (Baubarkeit und Reparatur).
    bauraum_min_laenge_mm: float = 0.0
    # Veraltet, wird nicht mehr benutzt - steht nur noch hier, damit Laeufe
    # von vor November 2026 (lauf.json) weiter geoeffnet werden koennen.
    bauraum_hoehe_mm: float = 320.0

    # Was bewertet wird. Entweder ein einzelner Schluessel aus
    # ERGEBNIS.txt oder eine Formel ueber mehreren:
    #
    #     abtrieb
    #     abtrieb / widerstand
    #     abtrieb - 0.46 * widerstand     <- Vorgabe des Teams, Oktober 2026
    #
    # Die Simulation schreibt rohe Zahlen, die Gewichtung passiert hier.
    # So laesst sie sich aendern, ohne eine einzige Rechnung zu wiederholen.
    zielgroesse: str = "abtrieb"
    richtung: str = "maximieren"

    # Dritter Grund aufzuhoeren: Das Ziel ist erreicht. Bleibt None, wenn
    # es keinen gibt - und das ist der Normalfall. Einen Zielwert kennt
    # man naemlich selten vorher: zu hoch gesetzt haelt er nie an, zu
    # niedrig haelt er an, bevor es interessant wird. Sinnvoll ist er,
    # wenn ein Wert von aussen vorgegeben ist ("der Vorjahresfluegel
    # hatte 2,4 - alles darueber reicht uns").
    zielwert: float | None = None

    # Harte Nebenbedingungen, je eine je Eintrag:
    #
    #     ["widerstand < 0.7", "cp_min > -8"]
    #
    # Wer eine davon verletzt, landet GRUNDSAETZLICH hinter jedem, der
    # alle einhaelt - egal wie gut seine Guete ist. Das ist der
    # Unterschied zu einer Strafe in der Zielformel: Eine Strafe ist ein
    # Handel ("die Grenze darf ich reissen, wenn ich genug Abtrieb dafuer
    # bekomme"), und genau diesen Handel nimmt der Algorithmus auch an.
    # Eine Nebenbedingung ist kein Handel.
    #
    # Unter den Verletzern gewinnt der mit dem kleinsten Verstoss - sonst
    # haette eine Population, in der anfangs niemand die Grenzen einhaelt,
    # keine Richtung, in die sie sich verbessern koennte.
    nebenbedingungen: list[str] = field(default_factory=list)

    # Stroemung, die nicht zur Ruhe kommt (Cl oder Cd schwanken ueber die
    # letzten Schritte um mehr als diesen Anteil), gilt als Nebenbedingung -
    # seit 13.11.2026 NICHT mehr als gescheitert: Ihre Mittelwerte zaehlen,
    # sie steht aber hinter allen ruhigen Entwuerfen, und unter den unruhigen
    # gewinnt der ruhigste. So weiss der Algorithmus, wohin er sich bewegen
    # muss. Greift nur, wenn ERGEBNIS.txt cl_streuung/cd_streuung enthaelt
    # (Star-CCM+). None schaltet es ab.
    schwankung_max: float | None = 0.05

    # Gleiches Erbgut nicht zweimal rechnen (seit 13.11.2026). Die Elite
    # kommt unveraendert in die naechste Generation; in der Mini-Studie
    # wurden so 5 von 24 Kandidaten ein zweites Mal durch Star-CCM+
    # geschickt - mit exakt denselben Zahlen. Jetzt wird das Ergebnis aus
    # der frueheren Generation uebernommen (ERGEBNIS.txt mit
    # "uebernommen_von"). False rechnet wie frueher alles neu.
    wiederverwenden: bool = True

    # Anstellwinkel-Sweep (Phi, 13./14.11.2026). Leer = wie bisher.
    #
    # Sonst wird jeder Kandidat ("Variante") bei jedem dieser Winkel
    # gerechnet ("Konfiguration") - alle in EINER Star-CCM+-Rechnung, parallel
    # in eigenen Regionen. Das Werkzeug platziert die Variante wie immer
    # (0 Grad); gedreht wird erst in Star-CCM+, der ganze Aufbau um die Nase
    # (Leading Edge) des Hauptelements, positiv = mehr Wirkung (Abtrieb:
    # Nase nach unten). Die Uebersicht nennt dem Makro je Winkel die Drehung
    # um z und die Nasenhoehe (sweep_hoehe).
    # Repraesentativ fuer die Variante ist die Konfiguration mit dem
    # hoechsten Abtrieb - oder, mit sweep_ziel_abtrieb, Phis Regel (unten);
    # mit ihren Zahlen wird bewertet und verglichen.
    # Alle Konfigurationen stehen in sweep.csv im Kandidatenordner.
    #
    # Beispiel Phi: [-2, -1, -0.5, 0, 0.5, 1, 2]
    sweep_winkel: list[float] = field(default_factory=list)
    # Drehpunkt ist immer die Leading Edge des Hauptelements (Phi).
    # Hoehe je Winkel: "nase" = Nase bleibt, wo sie bei 0 Grad ist (reine
    # Drehung um die Nase, wie ein Nicken - Vorgabe, Entscheidung Marco
    # 15.11.2026, so beschreibt es auch Phi). Der tiefste Punkt wandert dabei
    # um wenige Millimeter (Beispiel G03-K03: 42,2 mm bei -2 Grad, 47,4 mm
    # bei +2 Grad); nur bei 0 Grad steht er genau auf bodenabstand_mm.
    # "tiefster_punkt" = nach dem Drehen wieder mit dem tiefsten Punkt auf
    # bodenabstand_mm (Stand 13.11., Profilvergleich bei gleichem Bodenabstand).
    sweep_hoehe: str = "nase"

    # Welcher Winkel zaehlt (Phi, 14.11.2026; umgesetzt 16.11.2026)?
    # None = wie bisher der Winkel mit dem hoechsten Abtrieb.
    # Eine Zahl = Ziel-Abtrieb (Beiwert wie "abtrieb" in ERGEBNIS.txt): Unter
    # den Winkeln, die ihn erreichen, zaehlt der mit dem kleinsten
    # Widerstand - zwischen zwei Winkeln geradlinig interpoliert, mit
    # Sicherheitsabstand zur Abloesung, unruhige Winkel nicht. Erreicht keiner
    # das Ziel, ist die Variante unzulaessig (Verstoss = Abstand zum Ziel).
    # Passende Zielgroesse dazu: "widerstand", minimieren. Siehe winkel.py.
    sweep_ziel_abtrieb: float | None = None
    # V3 (Entscheidung Marco 23.11.2026): "pareto" = kein Ziel-Abtrieb; es
    # zaehlt der nutzbare Winkel mit dem meisten Abtrieb, und Phis Framework
    # sucht mit NSGA-II die beste Reihe aus Abtrieb und Widerstand.
    # "ziel" = wie bisher (sweep_ziel_abtrieb bzw. hoechster Abtrieb).
    sweep_wahl: str = "ziel"
    # Mindestabstand zum Winkel, ab dem der Abtrieb wieder faellt (Abloesung).
    sweep_abloese_abstand_grad: float = 1.5
    # Unruhe in drei Klassen (V4, Entscheidung Marco 23.11.2026, siehe
    # unruhe.py): ruhig / periodisch / driftend. Ein periodisch schwingender
    # Winkel ist nutzbar, wenn seine Schwingung gleichmaessig ist; gerechnet
    # wird dann mit dem Mittel ueber ganze Schwingungen. False = wie bis zum
    # 23.11. (unruhig = nicht nutzbar). Die Schwellen sind vorlaeufig, bis
    # Test B3/B4 zeigt, ab welcher Schwingung der Mittelwert nicht mehr taugt.
    unruhe_klassen: bool = False
    # V12 (Entscheidung Marco 23.11.2026): Kantenradien nach T 2.4.1 - Nase des
    # vordersten Elements >= 3 mm (wird aufgedickt), Hinterkante des letzten
    # >= 2 mm dick und halbrund, Gurney-Kante halbrund (siehe wing.py).
    # False = wie bis zum 23.11.
    kantenradien: bool = False
    # V13 (Entscheidung Marco 24.11.2026): so viele Startentwuerfe mit der Lage
    # der Flaps aus der Motorsport-Literatur (dd_baubar.LITERATUR_LAGEN),
    # hoechstens ein Viertel der Population. 0 = aus (wie bis zum 24.11.).
    literatur_starts: int = 0
    unruhe_drift_max: float = 0.01
    unruhe_spanne_max: float = 0.20
    unruhe_perioden_min: int = 2

    # Hoehe ueber der Strasse fuer die Simulation: Abstand vom tiefsten
    # Punkt des ganzen Fluegels zur Strasse (y = 0 in der Basis-Simulation).
    # Wird NICHT optimiert - er gilt fuer jeden Kandidaten gleich. Darf nicht
    # unter bauraum_unterkante_mm (30) liegen.
    #
    # 45 mm = 30 mm Mindesthoehe + 15 mm Sicherheit. Die Sicherheit faengt ab,
    # was den Fluegel im Fahrbetrieb naeher an die Strasse bringt: Nicken
    # beim Bremsen, Wanken in der Kurve (die Fluegelenden sitzen weit aussen),
    # Sturz, Reifeneinfederung, Durchbiegung unter Last. 15 mm ist eine
    # Schaetzung (Marco, 08.11.2026: "mit etwas Sicherheit, nie unter 30") -
    # sobald die Federwegsmessung Zahlen liefert, hier ersetzen.
    bodenabstand_mm: float = 45.0

    # Punkte je Profilseite fuer den CAD-Export.
    punkte_je_seite: int = solidworks.PUNKTE_JE_SEITE
    verteilung: str = "kosinus"

    # Vorfilter
    geometrie_pruefen: bool = True       # kaputte Geometrie - immer sinnvoll
    bauraum_pruefen: bool = True         # Bauraumgrenzen einhalten
    # Ein Kandidat, den der Vorfilter verwerfen wuerde (zu lang, zu hoch,
    # Spalt zu eng), wird gleich beim Erzeugen durch einen neuen ersetzt -
    # bis zu NACHZIEHEN_MAX Versuche. Sonst bestuende eine Generation mit
    # drei Elementen zu mehr als drei Vierteln aus Ausschuss, und der
    # Algorithmus haette kaum etwas, woraus er lernen koennte.
    nachziehen: bool = True
    # Das Panelverfahren sortiert NICHT vor. Bewertet wird in dieser Studie
    # allein mit CFD; ein zweites, groeberes Verfahren daneben duerfte keine
    # Kandidaten aussortieren, bevor die Simulation sie gesehen hat. Wer
    # einen schnellen Probelauf ohne CFD fahren will, schaltet es wieder ein.
    stroemung_vorfiltern: bool = False

    # Wertebereiche der Lagegroessen - genau die "Range", in der der
    # Algorithmus schrauben darf.
    #
    # Bewusst weit gesetzt: Rechenzeit und Ressourcen sind da, und eine
    # enge Spanne findet nur, was man ohnehin erwartet haette. Der Preis
    # ist, dass mehr Unsinn entsteht - Elemente, die sich durchdringen,
    # Spalte von einem Zehntelmillimeter. Den faengt der Geometriefilter
    # vor dem Export ab; er kostet Millisekunden, keine Rechenzeit.
    #
    # Wer spaeter einen gezielten Nachlauf um einen gefundenen Entwurf
    # herum machen will, setzt sie eng - dann steckt der Algorithmus
    # seine Bewertungen in die Feinheiten statt in die Grundform.
    haupt_sehne_min_mm: float = 60.0     # Sehne des Hauptelements
    haupt_sehne_max_mm: float = 580.0    # laenger passt nicht in den Bauraum
    verhaeltnis_min_prozent: float = 10.0   # Folgeelemente, in % vom Main
    verhaeltnis_max_prozent: float = 110.0  # Flaps hoechstens 110 % vom Main (19.11.)
    winkel_min_grad: float = -10.0
    winkel_max_grad: float = 60.0
    # Absolut in mm (Phi, 16.11.2026) - siehe optimize.Grenzen. Bis 15a stand
    # hier ein Anteil der eigenen Sehne (overlap_min/-max, spalt_min/-max).
    overlap_von_mm: float = 0.0
    overlap_bis_mm: float = 50.0
    spalt_von_mm: float = wing.MIN_SLOT_MM
    spalt_bis_mm: float = 30.0
    # Winkel relativ zum Nachbarn (19.11.2026, siehe optimize.Grenzen). Aus,
    # damit alte Laeufe (lauf.json, aufbau.json) unveraendert weiterlaufen; das
    # DD-Framework schaltet es fuer neue Projekte ein.
    winkel_relativ: bool = False
    haupt_winkel_min_grad: float = -5.0
    haupt_winkel_max_grad: float = 20.0
    flap_winkel_min_grad: float = 5.0
    flap_winkel_max_grad: float = 35.0
    slat_winkel_min_grad: float = -35.0
    slat_winkel_max_grad: float = 5.0
    # Fertigungsgrenze. Eine eigene Grenze fuer das Rechennetz (4 mm, 15.11.2026) wurde
    # am selben Tag wieder gestrichen (Marco): Das Netz hat sich dem Fluegel anzupassen,
    # nicht umgekehrt - dafuer sorgt in der Basis-Sim "Surface Proximity" (feste Zahl
    # von Zellen quer durch jeden Spalt, egal wie eng).
    min_spalt_mm: float = wing.MIN_SLOT_MM
    # Der Schlitz muss sich verengen: Eintritt mindestens 1,1 x Austritt
    # (siehe wing.MIN_VERENGUNG; 0 = nicht pruefen). Seit 16.11.2026.
    min_verengung: float = wing.MIN_VERENGUNG

    def grenzen(self) -> optimize.Grenzen:
        return optimize.Grenzen(
            min_spalt_mm=self.min_spalt_mm,
            min_verengung=self.min_verengung,
            max_winkel_grad=self.winkel_max_grad,
            min_winkel_grad=self.winkel_min_grad,
            haupt_sehne_min_mm=self.haupt_sehne_min_mm,
            haupt_sehne_max_mm=self.haupt_sehne_max_mm,
            verhaeltnis_min_prozent=self.verhaeltnis_min_prozent,
            verhaeltnis_max_prozent=self.verhaeltnis_max_prozent,
            overlap_von_mm=self.overlap_von_mm, overlap_bis_mm=self.overlap_bis_mm,
            spalt_von_mm=self.spalt_von_mm, spalt_bis_mm=self.spalt_bis_mm,
            winkel_relativ=self.winkel_relativ,
            haupt_winkel_min_grad=self.haupt_winkel_min_grad,
            haupt_winkel_max_grad=self.haupt_winkel_max_grad,
            flap_winkel_min_grad=self.flap_winkel_min_grad,
            flap_winkel_max_grad=self.flap_winkel_max_grad,
            slat_winkel_min_grad=self.slat_winkel_min_grad,
            slat_winkel_max_grad=self.slat_winkel_max_grad,
            bauraum_pruefen=self.bauraum_pruefen,
            nase_min_mm=wing.NASE_MIN_RADIUS_MM if self.kantenradien else 0.0,
            hinterkante_min_mm=wing.HINTERKANTE_RUND_MIN_MM if self.kantenradien else 0.0)

    def bauraum(self) -> wing.BuildSpace:
        """Der Kasten, in den jeder Kandidat passen muss.

        Laenge wie vorgegeben. Hoehe: vom tiefsten Punkt des Fluegels
        (bodenabstand_mm) bis zur Oberkante des Bauraums.
        """
        return wing.BuildSpace(
            depth_mm=self.bauraum_tiefe_mm, floor_mm=self.bodenabstand_mm,
            height_mm=max(0.0, self.bauraum_oberkante_mm - self.bodenabstand_mm))

    def bauraum_probleme(self) -> list[str]:
        """Passen Bodenabstand und Bauraum ueberhaupt zusammen?"""
        probleme = []
        if self.bodenabstand_mm < self.bauraum_unterkante_mm - 1e-9:
            probleme.append(
                f"Bodenabstand {self.bodenabstand_mm:g} mm liegt unter der "
                f"Mindesthoehe von {self.bauraum_unterkante_mm:g} mm.")
        if self.bodenabstand_mm >= self.bauraum_oberkante_mm:
            probleme.append(
                f"Bodenabstand {self.bodenabstand_mm:g} mm liegt nicht unter der "
                f"Oberkante des Bauraums ({self.bauraum_oberkante_mm:g} mm).")
        if self.bauraum_tiefe_mm <= 0:
            probleme.append("Die Bauraum-Laenge muss groesser als null sein.")
        if self.bauraum_min_laenge_mm > self.bauraum_tiefe_mm:
            probleme.append(
                f"Mindestlaenge {self.bauraum_min_laenge_mm:g} mm ist groesser als die "
                f"Bauraum-Laenge ({self.bauraum_tiefe_mm:g} mm).")
        return probleme

    def sweep_liste(self) -> list[float]:
        """Die Sweep-Winkel sortiert und ohne Doppelte (leer = kein Sweep)."""
        return sorted({round(float(w), 4) for w in (self.sweep_winkel or [])})

    def sweep_probleme(self) -> list[str]:
        """Taugen die Sweep-Angaben?"""
        probleme = []
        try:
            winkel = self.sweep_liste()
        except (TypeError, ValueError):
            return [f"Sweep-Winkel {self.sweep_winkel!r} sind keine Zahlen."]
        if any(abs(w) > SWEEP_WINKEL_MAX for w in winkel):
            probleme.append(f"Sweep-Winkel nur bis +-{SWEEP_WINKEL_MAX:g} Grad.")
        if len(winkel) == 1:
            probleme.append("Ein Sweep braucht mindestens zwei Winkel (oder gar keinen).")
        if winkel and 0.0 not in winkel:
            probleme.append("Der Sweep muss 0 Grad enthalten - den rechnet die Master-Kette "
                            "der Basis-Sim, die anderen Winkel die Ketten AOA_1, AOA_2, ...")
        if self.sweep_ziel_abtrieb is not None:
            try:
                if not float(self.sweep_ziel_abtrieb) > 0:
                    probleme.append("Ziel-Abtrieb muss groesser als null sein (leer = hoechster "
                                    "Abtrieb zaehlt).")
            except (TypeError, ValueError):
                probleme.append(f"Ziel-Abtrieb {self.sweep_ziel_abtrieb!r} ist keine Zahl.")
        if float(self.sweep_abloese_abstand_grad) < 0:
            probleme.append("Abstand zur Abloesung darf nicht negativ sein.")
        if self.sweep_wahl not in SWEEP_WAHLEN:
            probleme.append(f"sweep_wahl '{self.sweep_wahl}' unbekannt - "
                            f"erlaubt: {', '.join(SWEEP_WAHLEN)}.")
        elif self.sweep_wahl == "pareto" and self.sweep_ziel_abtrieb is not None:
            probleme.append("Pareto-Lauf: kein Ziel-Abtrieb angeben (die Wahl des Winkels "
                            "nimmt den meisten nutzbaren Abtrieb).")
        if self.sweep_hoehe not in SWEEP_HOEHEN:
            probleme.append(f"sweep_hoehe '{self.sweep_hoehe}' unbekannt - "
                            f"erlaubt: {', '.join(SWEEP_HOEHEN)}.")
        return probleme


# Schluessel aus Laeufen, deren Erbgut ein anderes Format hat (siehe konfiguration).
ALTE_SCHLUESSEL = ("overlap_min", "overlap_max", "spalt_min", "spalt_max")

# Hoechstens so viele Ersatzversuche je Kandidat (siehe nachziehen).
NACHZIEHEN_MAX = 100

# Groesster erlaubter Sweep-Winkel - darueber ist es kein Sweep um die
# Einbaulage mehr, sondern ein anderer Fluegel.
SWEEP_WINKEL_MAX = 15.0


SWEEP_HOEHEN = ("tiefster_punkt", "nase")
SWEEP_WAHLEN = ("ziel", "pareto")

# Je Konfiguration schreibt das Makro (oder das Panelverfahren) diese Werte
# als konfig_<i>_<name> in ERGEBNIS.txt, i = 1, 2, ... in der Reihenfolge
# der Winkel; dazu sweep_konfigurationen = Anzahl.
KONFIG_WERTE = ("winkel_grad", "status", "grund", "abtrieb", "widerstand", "cl", "cd",
                "cl_streuung", "cd_streuung", "cp_min", "yplus_max", "rueckstroemung",
                "stationaer", "konvergiert", "tiefster_punkt_mm", "nase_ueber_strasse_mm",
                # V4 (23.11.2026, unruhe.py)
                "unruhe", "unruhe_nutzbar", "cl_spanne", "cd_spanne", "perioden", "mittel")
# Diese Werte werden fuer den Kandidaten von der repraesentativen
# Konfiguration uebernommen (der Rest - iterationen, dauer_s ... - gilt fuer
# die ganze Rechnung).
KONFIG_UEBERNEHMEN = ("abtrieb", "widerstand", "cl", "cd", "cl_streuung", "cd_streuung",
                      "cp_min", "yplus_max", "rueckstroemung", "stationaer", "konvergiert",
                      "tiefster_punkt_mm", "nase_ueber_strasse_mm", "unruhe")
SWEEP_SPALTEN = ("winkel_grad", "status", "abtrieb", "widerstand", "rueckstroemung",
                 "stationaer", "cl_streuung", "cd_streuung", "cp_min", "yplus_max",
                 "nase_ueber_strasse_mm", "tiefster_punkt_mm", "unruhe", "cl_spanne",
                 "cd_spanne", "grund")


def sweep_konfigurationen(werte: dict) -> list[dict]:
    """Die Konfigurationen aus einer ERGEBNIS.txt (konfig_1_..., konfig_2_...)."""
    try:
        anzahl = int(werte.get("sweep_konfigurationen", 0))
    except (TypeError, ValueError):
        return []
    liste = []
    for i in range(1, anzahl + 1):
        k = {name: werte[f"konfig_{i}_{name}"] for name in KONFIG_WERTE
             if f"konfig_{i}_{name}" in werte}
        if "status" not in k:
            k["status"] = "fehler"
            k.setdefault("grund", "keine Werte")
        k["nummer"] = i
        liste.append(k)
    return liste


def sweep_auswerten(werte: dict, ziel_abtrieb: float | None = None,
                    abloese_abstand_grad: float = 1.5,
                    schwankung_max: float | None = None, wahl: str = "ziel") -> dict:
    """Aus den Konfigurationen die repraesentative waehlen.

    Ohne ziel_abtrieb: die mit dem hoechsten Abtrieb (Stand 13.11.2026).
    Mit ziel_abtrieb: Phis Regel (winkel.py) - kleinster Widerstand unter
    den Winkeln, die das Ziel erreichen, interpoliert, mit Abstand zur
    Abloesung. Dann kommen dazu: sweep_ziel_abtrieb, sweep_abtrieb_nutzbar
    (daran haengt die Nebenbedingung), sweep_zielverstoss,
    repraesentant_interpoliert, sweep_hinweise.

    Ihre Zahlen werden die des Kandidaten - abtrieb, widerstand, Streuung,
    Rueckstroemung ... -, damit Zielgroesse und Nebenbedingungen (Ziel-cL,
    Schwankung) fuer sie gelten. Dazu kommen repraesentant_winkel_grad, die
    Spanne des Abtriebs ueber alle Winkel und wie viele gelangen. Gescheiterte
    Konfigurationen zaehlen nicht; gelingt keine, ist der Kandidat
    gescheitert. Die konfig_*-Zeilen bleiben stehen.

    wahl "pareto" (V3, 23.11.2026): ohne Ziel - es zaehlt der nutzbare Winkel
    mit dem meisten Abtrieb (winkel.waehlen mit ziel None); dazu
    sweep_wahl = pareto, sweep_zielverstoss 0 (nutzbar) bzw. 1 (kein Winkel
    nutzbar), sweep_abtrieb_bewertung = der nutzbare Abtrieb.

    Ohne Sweep oder schon ausgewertet: unveraendert zurueck.
    """
    konfig = sweep_konfigurationen(werte)
    if not konfig or "repraesentant_winkel_grad" in werte:
        return dict(werte)
    neu = dict(werte)
    gelungen = []
    for k in konfig:
        if str(k.get("status", "")).lower() == "ok":
            try:
                gelungen.append((float(k["abtrieb"]), k))
            except (KeyError, TypeError, ValueError):
                pass
    neu["sweep_gelungen"] = len(gelungen)
    neu["sweep_winkel"] = " ".join(f"{float(k.get('winkel_grad', 0)):+g}" for k in konfig)
    if not gelungen:
        if str(neu.get("status", "")).lower() == "ok":
            neu["status"] = "fehler"
        gruende = "; ".join(f"{float(k.get('winkel_grad', 0)):+g}: {k.get('grund', '?')}"
                            for k in konfig)
        neu.setdefault("grund", "")
        neu["grund"] = (str(neu["grund"]) + " " if neu["grund"] else "") + \
            f"keine Konfiguration gelungen ({gruende})"[:400]
        return neu
    abtrieb, rep = max(gelungen, key=lambda g: g[0])
    neu["sweep_abtrieb_min"] = min(g[0] for g in gelungen)
    neu["sweep_abtrieb_max"] = abtrieb
    pareto = str(wahl).lower() == "pareto"
    if ziel_abtrieb is not None or pareto:
        ziel = None if pareto else float(ziel_abtrieb)
        wahl = winkel.waehlen(konfig, ziel, float(abloese_abstand_grad), schwankung_max)
        if wahl is not None:
            rep = wahl.punkt
            if pareto:
                neu["sweep_wahl"] = "pareto"
            else:
                neu["sweep_ziel_abtrieb"] = float(ziel_abtrieb)
            neu["sweep_abtrieb_nutzbar"] = round(wahl.abtrieb_nutzbar, 6)
            neu["sweep_zielverstoss"] = round(wahl.verstoss, 6)
            # Was das Framework als C_L bewertet: Ziel*(1 - Verstoss). Gleich dem
            # nutzbaren Abtrieb, solange ein Winkel nutzbar ist; ohne nutzbaren
            # Winkel um das Ziel kleiner (immer hinter allen nutzbaren Entwuerfen).
            # Pareto: der nutzbare Abtrieb; ohne nutzbaren Winkel haelt der
            # Constraint "Nutzbar" den Entwurf aus der Pareto-Reihe.
            neu["sweep_abtrieb_bewertung"] = round(
                wahl.abtrieb_nutzbar if (wahl.zulaessig or pareto)
                else float(ziel_abtrieb) * (1.0 - wahl.verstoss), 6)
            neu["sweep_winkel_nutzbar"] = "nein" if any(
                h.startswith("kein Winkel nutzbar") for h in wahl.hinweise) else "ja"
            neu["repraesentant_interpoliert"] = "ja" if wahl.interpoliert else "nein"
            if wahl.abloese_winkel is not None:
                neu["sweep_abloese_winkel_grad"] = wahl.abloese_winkel
            if wahl.hinweise:
                neu["sweep_hinweise"] = " | ".join(wahl.hinweise).replace("#", "")[:600]
    for name in KONFIG_UEBERNEHMEN:
        if name in rep:
            v = rep[name]
            neu[name] = round(v, 6) if isinstance(v, float) else v
    neu["repraesentant_winkel_grad"] = round(float(rep.get("winkel_grad", 0.0)), 4)
    neu["repraesentant_konfiguration"] = int(rep["nummer"])
    return neu


# Phis Ergebnisdatei je Variante (14.11.2026): genau eine Zeile je Winkel.
AOA_DATEI = "AOA_results.csv"


def aoa_ergebnisse_schreiben(ordner: Path, konfig: list[dict]) -> Path:
    """AOA_results.csv nach Phis Vorgabe: candidate_id, aoa_deg, C_D, C_L, status.

    C_L mit Phis Vorzeichen: Abtrieb ist negativ (C_L <= -C_L,min). Liefert
    das Makro kein cl, wird -abtrieb geschrieben."""
    pfad = Path(ordner) / AOA_DATEI
    zeilen = ["candidate_id,aoa_deg,C_D,C_L,status"]
    for k in sorted(konfig, key=lambda k: float(k.get("winkel_grad", 0))):
        cd = k.get("cd", k.get("widerstand", ""))
        if "cl" in k:
            cl = k["cl"]
        else:
            try:
                cl = -float(k["abtrieb"])
            except (KeyError, TypeError, ValueError):
                cl = ""
        status = "ok" if str(k.get("status", "")).lower() == "ok" else "failed"
        zeilen.append(f"{Path(ordner).name},{float(k.get('winkel_grad', 0)):g},{cd},{cl},{status}")
    pfad.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return pfad


def sweep_regel_lesen(ordner: Path) -> dict:
    """Die Wahl-Regel aus der Uebersicht des Kandidaten (sweep_regel_zeilen).
    Leer, wenn keine drinsteht (dann zaehlt der hoechste Abtrieb)."""
    for datei in sorted(Path(ordner).glob("*.txt")):
        if datei.name in (ERGEBNISDATEI, "herkunft.txt", "parameter.txt") \
                or datei.name.startswith("profil"):
            continue
        try:
            u = lies_ergebnis(datei)
        except OSError:
            continue
        if "anzahl_elemente" not in u:
            continue
        regel = {}
        pareto = str(u.get("sweep_wahl", "")).lower() == "pareto"
        if pareto:
            regel["wahl"] = "pareto"
        if isinstance(u.get("sweep_ziel_abtrieb"), float) or pareto:
            if not pareto:
                regel["ziel_abtrieb"] = u["sweep_ziel_abtrieb"]
            if isinstance(u.get("sweep_abloese_abstand_grad"), float):
                regel["abloese_abstand_grad"] = u["sweep_abloese_abstand_grad"]
            if isinstance(u.get("sweep_schwankung_max"), float):
                regel["schwankung_max"] = u["sweep_schwankung_max"]
        if str(u.get("sweep_unruhe_klassen", "")).lower() == "ja":
            unruhe_regel = {}
            for name in ("drift_max", "spanne_max"):
                if isinstance(u.get(f"sweep_unruhe_{name}"), float):
                    unruhe_regel[name] = u[f"sweep_unruhe_{name}"]
            if isinstance(u.get("sweep_unruhe_perioden_min"), float):
                unruhe_regel["perioden_min"] = int(u["sweep_unruhe_perioden_min"])
            regel["unruhe"] = unruhe_regel
        return regel
    return {}


def sweep_datei_auswerten(ordner: Path) -> bool:
    """ERGEBNIS.txt eines Kandidaten mit Sweep auswerten und sweep.csv
    schreiben. True, wenn jetzt ausgewertet (vorher noch nicht)."""
    datei = Path(ordner) / ERGEBNISDATEI
    try:
        werte = dict(lies_ergebnis(datei))
    except (OSError, ValueError):
        return False
    konfig = sweep_konfigurationen(werte)
    if not konfig or "repraesentant_winkel_grad" in werte:
        return False
    regel = sweep_regel_lesen(ordner)
    unruhe_regel = regel.pop("unruhe", None)
    if unruhe_regel is not None:
        # V4 (23.11.2026): Klassen ruhig/periodisch/driftend aus den Verlaeufen
        from . import unruhe
        werte = unruhe.ergaenzen(ordner, werte, schwankung_max=regel.get("schwankung_max", 0.05),
                                 **unruhe_regel)
        konfig = sweep_konfigurationen(werte)
    neu = sweep_auswerten(werte, **regel)
    aoa_ergebnisse_schreiben(ordner, konfig)
    with open(Path(ordner) / SWEEPDATEI, "w", encoding="utf-8") as f:
        f.write(";".join(SWEEP_SPALTEN) + "\n")
        for k in sorted(konfig, key=lambda k: float(k.get("winkel_grad", 0))):
            f.write(";".join(str(k.get(s, "")).replace(";", ",") for s in SWEEP_SPALTEN) + "\n")
    schreibe_ergebnis(datei, neu)
    return True


def sweep_fuer_uebersicht(platziert: list, cfg: "Laufkonfiguration", main_index: int,
                          nase_mm: float) -> list[str]:
    """Die Zeilen, mit denen die Uebersicht dem Makro den Sweep beschreibt.

    Je Winkel (in der Reihenfolge von sweep_liste):
      sweep_winkel_grad      der Sweep-Winkel, + = mehr Wirkung
      sweep_drehung_z_grad   so dreht das Makro um +z (Abtrieb: = Winkel,
                             Auftrieb: = -Winkel) - um die Nase des Hauptelements
      sweep_nase_mm          so hoch steht danach die Nase ueber der Strasse
    Leer ohne Sweep.
    """
    winkel = cfg.sweep_liste()
    if not winkel:
        return []
    nase0 = np.asarray(platziert[main_index].leading_edge, dtype=float)
    tiefster0 = min(float(e.contour[:, 1].min()) for e in platziert) - nase0[1]
    hoehen, tiefste = [], []
    for w in winkel:
        gedreht = wing.drehen(platziert, w, cfg.abtriebsrichtung, main_index)
        nase = np.asarray(gedreht[main_index].leading_edge, dtype=float)
        tiefster = min(float(e.contour[:, 1].min()) for e in gedreht) - nase[1]
        if cfg.sweep_hoehe == "nase":
            hoehen.append(float(nase_mm))
            tiefste.append(float(cfg.bodenabstand_mm) + (tiefster - tiefster0))
        else:
            # Die Nasenhoehe bei 0 Grad kommt aus dem CAD-Kern (genau so, wie
            # die STEP gebaut ist); verschoben wird um die Aenderung des
            # tiefsten Punkts.
            hoehen.append(float(nase_mm) + (tiefster0 - tiefster))
            tiefste.append(float(cfg.bodenabstand_mm))
    drehung = [w if cfg.abtriebsrichtung else -w for w in winkel]
    return [
        "",
        "# Anstellwinkel-Sweep - je Winkel eine Konfiguration (Region) in derselben Rechnung.",
        "# Drehpunkt: Nase (Leading Edge) des Hauptelements; + = mehr Wirkung.",
        "# 0 Grad rechnet die Master-Kette, die anderen der Reihe nach AOA_1, AOA_2, ...",
        f"sweep_anzahl = {len(winkel)}",
        "sweep_winkel_grad = " + " ".join(f"{w:g}" for w in winkel),
        "sweep_drehung_z_grad = " + " ".join(f"{d:g}" for d in drehung),
        "sweep_nase_mm = " + " ".join(f"{h:.4f}" for h in hoehen),
        "sweep_tiefster_mm = " + " ".join(f"{h:.4f}" for h in tiefste),
        f"sweep_hoehe = {cfg.sweep_hoehe}",
    ] + sweep_regel_zeilen(cfg)


def sweep_regel_zeilen(cfg: "Laufkonfiguration") -> list[str]:
    """Nach welcher Regel der zaehlende Winkel gewaehlt wird - steht in der
    Uebersicht, damit auch ein spaeteres Auswerten (cli sweep --auswerten,
    Treiber) ohne die Laufkonfiguration dieselbe Regel anwendet. Das Makro
    liest diese Zeilen nicht."""
    pareto = getattr(cfg, "sweep_wahl", "ziel") == "pareto"
    if cfg.sweep_ziel_abtrieb is None and not pareto:
        return []
    if pareto:
        zeilen = ["# Wahl des Winkels (Pareto, V3): der nutzbare Winkel mit dem meisten Abtrieb",
                  "sweep_wahl = pareto"]
    else:
        zeilen = ["# Wahl des Winkels (Phi): kleinster Widerstand bei mindestens diesem Abtrieb",
                  f"sweep_ziel_abtrieb = {float(cfg.sweep_ziel_abtrieb):g}"]
    zeilen.append(f"sweep_abloese_abstand_grad = {float(cfg.sweep_abloese_abstand_grad):g}")
    if cfg.schwankung_max is not None:
        zeilen.append(f"sweep_schwankung_max = {float(cfg.schwankung_max):g}")
    if getattr(cfg, "unruhe_klassen", False):
        zeilen += ["# Unruhe in Klassen (V4): periodisch schwingende Winkel mit gleichmaessiger "
                   "Schwingung sind nutzbar",
                   "sweep_unruhe_klassen = ja",
                   f"sweep_unruhe_drift_max = {float(cfg.unruhe_drift_max):g}",
                   f"sweep_unruhe_spanne_max = {float(cfg.unruhe_spanne_max):g}",
                   f"sweep_unruhe_perioden_min = {int(cfg.unruhe_perioden_min)}"]
    return zeilen


def sweep_in_ordner_eintragen(ordner: Path, winkel: list[float], abtriebsrichtung: bool = True,
                              hoehe: str = "nase") -> list[str]:
    """Einen fertigen Kandidatenordner (Uebersicht + Punktdateien, z. B. aus
    einer frueheren Studie) nachtraeglich mit einem Sweep versehen - zum
    Testen des Makros. Gerechnet wird an den Konturen, aus denen auch die
    STEP gebaut ist (Nase des Hauptelements im Ursprung). Vorhandene
    sweep_*-Zeilen werden ersetzt. Rueckgabe: die neuen Zeilen.
    """
    from . import kern

    cfg = Laufkonfiguration(sweep_winkel=list(winkel), abtriebsrichtung=abtriebsrichtung,
                            sweep_hoehe=hoehe)
    probleme = cfg.sweep_probleme()
    if probleme:
        raise ValueError("Sweep passt nicht:\n" + "\n".join(probleme))
    ordner = Path(ordner)
    uebersicht = solidworks.finde_uebersicht(ordner)
    text = uebersicht.read_text(encoding="utf-8")
    werte = {}
    for zeile in text.splitlines():
        zeile = zeile.split("#")[0]
        if "=" in zeile:
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    boden = float(werte["bodenabstand_mm"])
    nase0 = float(werte["nase_ueber_strasse_mm"])
    konturen = [np.asarray(k, dtype=float)[:, :2] for k, _, _ in kern.konturen_aus_ordner(ordner)[0]]
    tiefster0 = min(float(k[:, 1].min()) for k in konturen)
    liste = cfg.sweep_liste()
    drehung = [w if abtriebsrichtung else -w for w in liste]
    hoehen, tiefste = [], []
    for d in drehung:
        tiefster = min(float(geometry.rotate(k, d)[:, 1].min()) for k in konturen)
        if hoehe == "nase":
            hoehen.append(nase0)
            tiefste.append(boden + (tiefster - tiefster0))
        else:
            hoehen.append(nase0 + (tiefster0 - tiefster))
            tiefste.append(boden)
    zeilen = [
        "# Anstellwinkel-Sweep (nachtraeglich eingetragen) - je Winkel eine Konfiguration.",
        f"sweep_anzahl = {len(liste)}",
        "sweep_winkel_grad = " + " ".join(f"{w:g}" for w in liste),
        "sweep_drehung_z_grad = " + " ".join(f"{d:g}" for d in drehung),
        "sweep_nase_mm = " + " ".join(f"{h:.4f}" for h in hoehen),
        "sweep_tiefster_mm = " + " ".join(f"{h:.4f}" for h in tiefste),
        f"sweep_hoehe = {hoehe}",
    ]
    alt = [z for z in text.rstrip("\n").splitlines()
           if not z.strip().startswith("sweep_") and "Anstellwinkel-Sweep" not in z
           and "Drehpunkt: Nase" not in z and "0 Grad rechnet die Master-Kette" not in z
           and not z.strip().startswith("# Hoehe je Winkel")]
    while alt and not alt[-1].strip():
        alt.pop()
    uebersicht.write_text("\n".join(alt) + "\n\n" + "\n".join(zeilen) + "\n", encoding="utf-8")
    return zeilen


def bauraum_aus_config(cfg) -> dict:
    """Die Bauraum-Felder der Laufkonfiguration aus config/default.yaml.

    Aeltere Konfigurationen kennen noch hoehe_mm statt oberkante_mm; dann
    gilt Oberkante = Unterkante + Hoehe.
    """
    unter = float(cfg.get("bauraum.bodenabstand_mm", 30.0))
    ober = cfg.get("bauraum.oberkante_mm", None)
    if ober is None:
        ober = unter + float(cfg.get("bauraum.hoehe_mm", 320.0))
    return {"bauraum_tiefe_mm": float(cfg.get("bauraum.tiefe_mm", 580.0)),
            "bauraum_unterkante_mm": unter,
            "bauraum_oberkante_mm": float(ober)}


# ----------------------------------------------------------------------
# Ergebnisdateien
# ----------------------------------------------------------------------


def lies_ergebnis(path: str | Path) -> dict:
    """Liest die Schluessel-Wert-Datei, die die Simulation zurueckschreibt."""
    werte: dict[str, object] = {}
    for zeile in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile or "=" not in zeile:
            continue
        schluessel, wert = (teil.strip() for teil in zeile.split("=", 1))
        try:
            werte[schluessel.lower()] = float(wert)
        except ValueError:
            werte[schluessel.lower()] = wert
    return werte


# Was in Bestenliste und Bericht ueber jedem Entwurf steht (13.11.2026):
# nur die Zahlen, nach denen man einen Fluegel beurteilt - nicht die ganze
# ERGEBNIS.txt mit Bezugswerten, Iterationen und Laufzeit.
_KERNWERTE = (
    ("abtrieb", "Abtrieb", "{:.3f}"),
    ("widerstand", "Widerstand", "{:.4f}"),
    ("rueckstroemung", "Rueckstroemung", "{:.0%}"),
    ("cp_min", "Cp min", "{:.2f}"),
)
_NICHT_ZEIGEN = {"generation", "kandidat", "anzahl_elemente", "bodenabstand_mm",
                 "nase_ueber_strasse_mm", "v_ref_m_s", "rho_ref_kg_m3", "a_ref_m2",
                 "tiefster_punkt_mm", "iterationen", "gemittelt_ueber", "dauer_s",
                 "cl", "cd", "cl_streuung", "cd_streuung", "yplus_max",
                 "repraesentant_winkel_grad", "sweep_konfigurationen", "sweep_gelungen",
                 "sweep_abtrieb_min", "sweep_abtrieb_max", "sweep_ziel_abtrieb",
                 "sweep_abtrieb_nutzbar", "sweep_zielverstoss", "sweep_abloese_winkel_grad",
                 "sweep_abtrieb_bewertung"}


def kernwerte_text(werte: dict, trenner: str = "   ") -> str:
    """Die wichtigsten Zahlen eines Ergebnisses als eine kurze Zeile."""
    werte = werte or {}
    teile = []
    for schluessel, name, muster in _KERNWERTE:
        v = werte.get(schluessel)
        if isinstance(v, (int, float)):
            teile.append(f"{name} {muster.format(v)}")
    ab, wi = werte.get("abtrieb"), werte.get("widerstand")
    if isinstance(ab, (int, float)) and isinstance(wi, (int, float)) and wi > 0:
        teile.insert(2, f"L/D {ab / wi:.1f}")
    if str(werte.get("stationaer", "")).lower() == "nein":
        teile.append("Stroemung UNRUHIG")
    if isinstance(werte.get("repraesentant_winkel_grad"), (int, float)):
        teile.append(f"bei {werte['repraesentant_winkel_grad']:+g} Grad"
                     + (" (interpoliert)" if werte.get("repraesentant_interpoliert") == "ja"
                        else ""))
    if werte.get("uebernommen_von"):
        teile.append(f"(Ergebnis von {werte['uebernommen_von']})")
    if not teile:
        # Andere Bewertung (Panelverfahren, eigenes Programm): was es gibt
        teile = [f"{k} {v:.3f}" for k, v in werte.items()
                 if isinstance(v, float) and k not in _NICHT_ZEIGEN]
    return trenner.join(teile)


def _genom_schluessel(genom: np.ndarray) -> tuple:
    """Vergleichsschluessel fuer ein Erbgut - auf 12 Stellen, damit der Weg
    ueber JSON (float -> Text -> float) nichts aendert."""
    return tuple(round(float(v), 12) for v in genom)


def schreibe_ergebnis(path: str | Path, werte: dict) -> Path:
    """Schreibt eine Ergebnisdatei - fuer Tests und fuer den Vorfilter."""
    zeilen = ["# FSE Aero - Ergebnis eines Kandidaten",
              f"# {datetime.now().isoformat(timespec='seconds')}"]
    zeilen += [f"{k} = {v}" for k, v in werte.items()]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return path


class ZielFehler(ValueError):
    """Die Zielgroesse laesst sich mit diesen Werten nicht ausrechnen."""


# Was in einer Zielformel vorkommen darf. Bewusst wenig: Hier wird eine
# Bewertungsvorschrift ausgerechnet, kein Programm ausgefuehrt.
_ERLAUBT = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name,
            ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
            ast.USub, ast.UAdd, ast.Call)
_FUNKTIONEN = {"abs": abs, "min": min, "max": max}


def rechne_ziel(ausdruck: str, werte: dict) -> float:
    """Rechnet die Zielgroesse aus den Zahlen der Simulation aus.

    Der einfache Fall ist ein einzelner Schluessel:

        abtrieb

    Es darf aber auch eine Formel ueber mehreren Schluesseln sein:

        abtrieb - 0.46 * widerstand
        abtrieb / widerstand
        abtrieb - max(0, widerstand - 0.6) * 10

    Warum das hier steht und nicht in der Simulation: Die Simulation soll
    rohe Zahlen liefern - Abtrieb, Widerstand, Moment. Wer dort schon ein
    Verhaeltnis ausrechnet, wirft die Einzelwerte weg und kann die
    Gewichtung spaeter nicht mehr aendern, ohne alles neu zu rechnen. So
    aber steht in jeder ERGEBNIS.txt alles drin, und die Bewertung ist eine
    Zeile in der Konfiguration.

    Ausgewertet wird ueber den Syntaxbaum mit einer kurzen Positivliste -
    kein eval() auf fremden Text. In der Formel stehen darf: die
    Schluessel aus ERGEBNIS.txt, Zahlen, + - * / **, Klammern und
    abs/min/max.
    """
    ausdruck = (ausdruck or "").strip()
    if not ausdruck:
        raise ZielFehler("Es ist keine Zielgroesse angegeben.")

    zahlen = {schluessel: float(wert) for schluessel, wert in werte.items()
              if isinstance(wert, (int, float)) and not isinstance(wert, bool)}

    try:
        baum = ast.parse(ausdruck, mode="eval")
    except SyntaxError as fehler:
        raise ZielFehler(f"'{ausdruck}' ist keine gueltige Formel: {fehler.msg}"
                         ) from fehler

    for knoten in ast.walk(baum):
        if not isinstance(knoten, _ERLAUBT):
            raise ZielFehler(
                f"In der Zielgroesse ist '{type(knoten).__name__}' nicht "
                "erlaubt. Zugelassen sind Schluessel aus ERGEBNIS.txt, "
                "Zahlen, + - * / ** und abs/min/max.")
        if isinstance(knoten, ast.Call):
            if not isinstance(knoten.func, ast.Name) or \
                    knoten.func.id not in _FUNKTIONEN:
                raise ZielFehler("Erlaubt sind nur abs, min und max.")
        if isinstance(knoten, ast.Name) and knoten.id not in _FUNKTIONEN:
            if knoten.id.lower() not in zahlen:
                vorhanden = ", ".join(sorted(zahlen)) or "keine"
                raise ZielFehler(
                    f"'{knoten.id}' steht nicht in {ERGEBNISDATEI}. "
                    f"Vorhanden sind: {vorhanden}")

    umgebung = dict(_FUNKTIONEN)
    umgebung.update(zahlen)
    try:
        ergebnis = eval(compile(baum, "<zielgroesse>", "eval"),
                        {"__builtins__": {}}, umgebung)
    except ZeroDivisionError as fehler:
        raise ZielFehler("Division durch null in der Zielgroesse") from fehler

    if not isinstance(ergebnis, (int, float)) or isinstance(ergebnis, bool):
        raise ZielFehler("Die Zielgroesse ergibt keine Zahl.")
    wert = float(ergebnis)
    if not np.isfinite(wert):
        raise ZielFehler(f"Die Zielgroesse ergibt {wert}")
    return wert


# Die Vergleiche, die in einer Nebenbedingung stehen duerfen.
_VERGLEICHE = {"<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b,
               "<": lambda a, b: a < b, ">": lambda a, b: a > b}


def pruefe_bedingung(bedingung: str, werte: dict) -> tuple[bool, float]:
    """Prueft eine harte Nebenbedingung wie 'widerstand < 0.7'.

    Rueckgabe: (erfuellt, Verstoss). Der Verstoss ist null, wenn die
    Bedingung haelt, und sonst der Abstand zur Grenze - bezogen auf die
    Grenze selbst, damit sich mehrere Bedingungen vergleichen lassen.
    Ohne diesen Bezug wuerde eine Bedingung in Millimetern jede in
    Beiwerten uebertoenen, nur weil ihre Zahlen groesser sind.

    Links und rechts duerfen Formeln stehen, nicht nur einzelne Werte:

        widerstand < 0.7
        abtrieb / widerstand > 3.5
        cp_min > -8
    """
    text = (bedingung or "").strip()
    if not text:
        raise ZielFehler("Leere Nebenbedingung.")

    for zeichen in ("<=", ">=", "<", ">"):
        if zeichen in text:
            links, rechts = text.split(zeichen, 1)
            break
    else:
        raise ZielFehler(
            f"'{text}' ist keine Bedingung. Erwartet wird ein Vergleich "
            "mit <, <=, > oder >=, zum Beispiel 'widerstand < 0.7'.")

    a = rechne_ziel(links, werte)
    b = rechne_ziel(rechts, werte)
    if _VERGLEICHE[zeichen](a, b):
        return True, 0.0

    bezug = max(abs(b), 1e-9)
    return False, abs(a - b) / bezug


def _flagge(ordner: Path, name: str, text: str = "") -> Path:
    pfad = ordner / name
    pfad.write_text(
        (text + "\n" if text else "")
        + datetime.now().isoformat(timespec="seconds") + "\n", encoding="utf-8")
    return pfad


# ----------------------------------------------------------------------
# Der Lauf
# ----------------------------------------------------------------------


@dataclass
class Kandidat:
    nummer: int
    genom: list
    status: str = "offen"       # offen | bereit | fertig | gescheitert
    guete: float | None = None
    werte: dict = field(default_factory=dict)
    grund: str = ""
    # Woher dieser Entwurf kommt: Eltern, Entstehungsart, veraenderte Gene.
    # Steht auch als herkunft.txt im Kandidatenordner.
    herkunft: dict = field(default_factory=dict)


class Lauf:
    """Ein Optimierungslauf, dessen Zustand vollstaendig auf der Platte steht."""

    def __init__(self, ordner: str | Path, dna: ProfileDNA):
        self.ordner = Path(ordner)
        self.dna = dna
        self.zustand: dict = {}

    # -- Zustand ---------------------------------------------------------

    @property
    def zustandsdatei(self) -> Path:
        return self.ordner / ZUSTANDSDATEI

    def laden(self) -> None:
        if not self.zustandsdatei.exists():
            raise FileNotFoundError(
                f"Kein Lauf in {self.ordner} - zuerst 'schleife start' aufrufen")
        self.zustand = json.loads(self.zustandsdatei.read_text(encoding="utf-8"))
        # Ein Lauf, der mit einer aelteren Fassung begonnen wurde, kennt die
        # Bestenliste noch nicht. Er soll trotzdem weiterlaufen.
        self.zustand.setdefault("bestenliste", [])

    def speichern(self) -> None:
        self.ordner.mkdir(parents=True, exist_ok=True)
        # Erst daneben schreiben, dann umbenennen: Ein Abbruch mittendrin
        # darf keinen halben Zustand hinterlassen.
        vorlaeufig = self.zustandsdatei.with_suffix(".json.neu")
        vorlaeufig.write_text(
            json.dumps(self.zustand, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        ersetze_sicher(vorlaeufig, self.zustandsdatei)

    @property
    def konfiguration(self) -> Laufkonfiguration:
        daten = self.zustand["konfiguration"]
        alt = [k for k in ALTE_SCHLUESSEL if k in daten]
        if alt:
            # Das Erbgut solcher Laeufe traegt Overlap und Spalt als Anteil der
            # Sehne - mit dem neuen Werkzeug gelesen, gaebe das Fluegel mit
            # 0,1 mm Overlap. Lieber klar abbrechen.
            raise RuntimeError(
                f"{self.ordner.name}: Lauf mit Werkzeug-Stand vor 16.11.2026 begonnen "
                f"(Overlap/Spalt als Anteil der Sehne: {', '.join(alt)}). Bitte mit dem "
                "alten Werkzeug ansehen oder fortsetzen - oder neu starten.")
        return Laufkonfiguration(**daten)

    @property
    def generation(self) -> int:
        return int(self.zustand["generation"])

    def generationsordner(self, nummer: int | None = None) -> Path:
        nummer = self.generation if nummer is None else nummer
        return self.ordner / f"gen_{nummer:03d}"

    def kandidatenordner(self, nummer: int, generation: int | None = None) -> Path:
        return self.generationsordner(generation) / f"kandidat_{nummer:02d}"

    # -- Erbgut ----------------------------------------------------------

    def _erbgut(self) -> optimize.Erbgut:
        cfg = self.konfiguration
        namen = tuple(self.zustand["namen"])
        return optimize.Erbgut(
            dna=self.dna, space=cfg.bauraum(), anzahl=cfg.elemente,
            main_index=int(self.zustand["hauptelement"]),
            grenzen=cfg.grenzen(), inverted=cfg.abtriebsrichtung,
            namen=namen)

    # -- Start -----------------------------------------------------------

    def start(self, cfg: Laufkonfiguration, ueberschreiben: bool = False) -> None:
        """Legt den Lauf an und schreibt die erste Generation."""
        if self.zustandsdatei.exists() and not ueberschreiben:
            raise FileExistsError(
                f"In {self.ordner} laeuft bereits ein Lauf. Mit --neu "
                "ueberschreiben oder einen anderen Ordner waehlen.")
        probleme = cfg.bauraum_probleme()
        if probleme:
            raise ValueError("Bauraum passt nicht:\n" + "\n".join(probleme))
        probleme = cfg.sweep_probleme()
        if probleme:
            raise ValueError("Sweep passt nicht:\n" + "\n".join(probleme))
        if self.ordner.exists() and ueberschreiben:
            shutil.rmtree(self.ordner)
        self.ordner.mkdir(parents=True, exist_ok=True)

        saat, main_index = wing.default_wing(
            self.dna, count=cfg.elemente, space=cfg.bauraum(),
            inverted=cfg.abtriebsrichtung, slats=cfg.slats)
        # Kein Bodenbezug mehr: alle Elemente sitzen auf der gleichen Hoehe
        # und die Lage ist ohnehin relativ zum Hauptelement definiert.
        for element in saat:
            element.height_mm = 0.0

        self.zustand = {
            "programm": "FSE Aero",
            "begonnen": datetime.now().isoformat(timespec="seconds"),
            "konfiguration": asdict(cfg),
            "hauptelement": main_index,
            "namen": [e.name for e in saat],
            "generation": 0,
            "population": [],
            "verlauf": [],
            "bester": None,
            "bestenliste": [],
        }

        erbgut = self._erbgut()
        start = erbgut.von_elementen(saat)
        unten, oben = erbgut.bereiche()
        spanne = np.maximum(oben - unten, 1e-9)
        rng = np.random.default_rng(cfg.zufallszahl)

        # Startpopulation wie in optimize.py: Winkel und Woelbung aufgefaechert,
        # damit die Bandbreite von zahm bis scharf von Anfang an vertreten ist.
        winkel = [i * optimize.GENE_JE_ELEMENT + self.dna.n_modes + 2
                  for i in range(cfg.elemente)]
        form = [i * optimize.GENE_JE_ELEMENT + k
                for i in range(cfg.elemente) for k in range(self.dna.n_modes)]

        population = [start.copy()]
        nachgezogen = [0]
        # Der unterste Kandidat ist das Mittelwertprofil bei null Grad -
        # aerodynamisch belanglos, aber mit Sicherheit baubar.
        for faktor in np.linspace(0.0, 1.15, max(cfg.population - 1, 1)):
            for versuch in range(NACHZIEHEN_MAX + 1):
                kandidat = start + rng.normal(0.0, cfg.startstreuung * spanne)
                kandidat[winkel] = start[winkel] * faktor
                kandidat[form] = start[form] * faktor
                kandidat = np.clip(kandidat, unten, oben)
                if (not cfg.nachziehen or versuch == NACHZIEHEN_MAX
                        or not self._vorfilter(kandidat, erbgut, cfg)):
                    break
            population.append(kandidat)
            nachgezogen.append(versuch)
        population = population[:cfg.population]

        self.zustand["generation"] = 1
        self.zustand["population"] = [
            asdict(Kandidat(nummer=i + 1, genom=[float(v) for v in g],
                            herkunft={"art": "start", "eltern": [],
                                      "veraendert": [],
                                      **({"nachgezogen": n} if n else {})}))
            for i, (g, n) in enumerate(zip(population, nachgezogen))]
        self.speichern()
        self.exportiere_generation()

    # -- Export ----------------------------------------------------------

    def exportiere_generation(self) -> dict:
        """Schreibt die Geometrie aller offenen Kandidaten und setzt Flaggen."""
        cfg = self.konfiguration
        erbgut = self._erbgut()
        ordner = self.generationsordner()
        ordner.mkdir(parents=True, exist_ok=True)

        gezaehlt = {"exportiert": 0, "aussortiert": 0, "uebernommen": 0}
        frueher = self._gerechnete_genome() if cfg.wiederverwenden else {}
        for eintrag in self.zustand["population"]:
            kandidat = Kandidat(**eintrag)
            if kandidat.status != "offen":
                continue
            ziel = self.kandidatenordner(kandidat.nummer)
            ziel.mkdir(parents=True, exist_ok=True)

            genom = np.array(kandidat.genom, dtype=float)
            grund = self._vorfilter(genom, erbgut, cfg)
            if grund:
                # Gar nicht erst exportieren - das spart der Simulation eine
                # Rechnung, die nichts liefern kann.
                schreibe_ergebnis(ziel / ERGEBNISDATEI,
                                  {"status": "vorfilter", "grund": grund})
                _flagge(ziel, FLAGGE_FERTIG, "vom Vorfilter aussortiert")
                eintrag["status"] = "gescheitert"
                eintrag["grund"] = grund
                gezaehlt["aussortiert"] += 1
                continue

            elemente = erbgut.zu_elementen(genom)
            platziert = wing.assemble(self.dna, elemente, cfg.abtriebsrichtung,
                                      erbgut.main_index)
            solidworks.export_solidworks(
                platziert, ziel, main_index=erbgut.main_index,
                inverted=cfg.abtriebsrichtung, anzahl=cfg.punkte_je_seite,
                verteilung=cfg.verteilung, generation=self.generation,
                kandidat=kandidat.nummer, bodenabstand_mm=cfg.bodenabstand_mm)
            (ziel / "erbgut.json").write_text(
                json.dumps({"kennung": self.kennung(self.generation,
                                                    kandidat.nummer),
                            "nummer": kandidat.nummer,
                            "generation": self.generation,
                            "herkunft": kandidat.herkunft,
                            "erbgut": [float(v) for v in genom]},
                           indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
            (ziel / "herkunft.txt").write_text(
                self.herkunft_text(kandidat.nummer, kandidat.herkunft),
                encoding="utf-8")
            if cfg.sweep_liste():
                self._sweep_eintragen(ziel, platziert, erbgut, cfg)
            _flagge(ziel, FLAGGE_BEREIT, "Geometrie vollstaendig")
            eintrag["status"] = "bereit"
            gezaehlt["exportiert"] += 1

            vorbild = frueher.get(_genom_schluessel(genom))
            if vorbild is not None:
                werte = dict(lies_ergebnis(vorbild / ERGEBNISDATEI))
                herkunft_kennung = self.kennung(int(vorbild.parent.name.split("_")[1]),
                                                int(vorbild.name.split("_")[1]))
                werte.update({"generation": self.generation, "kandidat": kandidat.nummer,
                              "uebernommen_von": herkunft_kennung})
                schreibe_ergebnis(ziel / ERGEBNISDATEI, werte)
                if (vorbild / SWEEPDATEI).exists():
                    shutil.copy2(vorbild / SWEEPDATEI, ziel / SWEEPDATEI)
                _flagge(ziel, FLAGGE_FERTIG,
                        f"gleiches Erbgut wie {herkunft_kennung} - Ergebnis uebernommen, "
                        "nicht neu gerechnet")
                gezaehlt["uebernommen"] += 1

        _flagge(ordner, FLAGGE_ALLE_BEREIT,
                f"{gezaehlt['exportiert']} Kandidaten warten auf Bewertung")
        self.speichern()
        return gezaehlt

    def _sweep_eintragen(self, ziel: Path, platziert: list, erbgut: optimize.Erbgut,
                         cfg: Laufkonfiguration) -> None:
        """Die Sweep-Zeilen an die Uebersicht des Kandidaten haengen."""
        uebersicht = next((d for d in sorted(ziel.glob("*.txt"))
                           if not d.name.startswith("profil")
                           and d.name not in (ERGEBNISDATEI, "herkunft.txt", "parameter.txt")
                           and "anzahl_elemente" in d.read_text(encoding="utf-8")), None)
        if uebersicht is None:
            raise RuntimeError(f"{ziel.name}: keine Uebersicht fuer den Sweep gefunden")
        text = uebersicht.read_text(encoding="utf-8")
        m = re.search(r"^nase_ueber_strasse_mm\s*=\s*([-+0-9.eE]+)", text, re.M)
        if not m:
            raise RuntimeError(f"{ziel.name}: nase_ueber_strasse_mm fehlt in der Uebersicht")
        zeilen = sweep_fuer_uebersicht(platziert, cfg, erbgut.main_index, float(m.group(1)))
        uebersicht.write_text(text.rstrip("\n") + "\n" + "\n".join(zeilen) + "\n",
                              encoding="utf-8")

    def _gerechnete_genome(self) -> dict:
        """{Erbgut: Kandidatenordner} aller frueher erfolgreich bewerteten
        Kandidaten dieses Laufs (status ok in ERGEBNIS.txt)."""
        gefunden: dict = {}
        for ordner in sorted(self.ordner.glob("gen_*/kandidat_*")):
            try:
                if int(ordner.parent.name.split("_")[1]) >= self.generation:
                    continue
                if not (ordner / FLAGGE_FERTIG).exists():
                    continue
                werte = lies_ergebnis(ordner / ERGEBNISDATEI)
                if str(werte.get("status", "")).lower() != "ok":
                    continue
                genom = json.loads((ordner / "erbgut.json").read_text(encoding="utf-8"))["erbgut"]
            except (OSError, ValueError, KeyError, IndexError):
                continue
            gefunden.setdefault(_genom_schluessel(np.array(genom, dtype=float)), ordner)
        return gefunden

    def bewerte_mit_panelverfahren(self, nummer: int,
                                   generation: int | None = None) -> dict:
        """Bewertet einen Kandidaten mit dem eingebauten Panelverfahren.

        Ein Ersatz fuer die Simulation, und zwar ein ehrlicher: Die Zahlen
        sind reibungsfrei gerechnet, also brauchbar fuer Abtrieb und
        Druckverteilung, nicht fuer Widerstand und Abloesung. Sie sollen
        keine Entscheidung tragen.

        Wofuer es trotzdem gut ist: Damit laeuft die ganze Schleife auf
        einem beliebigen Rechner durch - ohne CAD, ohne Star-CCM+, ohne
        Rechenknoten. Man sieht in Minuten, ob die Maschinerie tut, was sie
        soll, und ob der Algorithmus ueberhaupt besser wird. Das ist etwas
        anderes, als einen Fluegel auszulegen.
        """
        from . import aero

        ordner = self.kandidatenordner(nummer, generation)
        erbgut_datei = ordner / "erbgut.json"
        if not erbgut_datei.exists():
            return {"status": "fehler", "grund": "erbgut.json fehlt"}

        cfg = self.konfiguration
        genom = np.array(json.loads(erbgut_datei.read_text(encoding="utf-8"))["erbgut"],
                         dtype=float)
        try:
            elemente = self._erbgut().zu_elementen(genom)
            platziert = wing.assemble(self.dna, elemente, cfg.abtriebsrichtung,
                                      self._erbgut().main_index)
            ergebnis = aero.solve(platziert, ground=False)
            # Anstellwinkel-Sweep: dieselben Konfigurationen, die das Makro
            # in Star-CCM+ rechnen wuerde, im selben Format (konfig_<i>_...).
            konfig = {}
            for i, w in enumerate(cfg.sweep_liste(), start=1):
                gedreht = wing.drehen(platziert, w, cfg.abtriebsrichtung,
                                      self._erbgut().main_index)
                e = aero.solve(gedreht, ground=False)
                konfig.update({f"konfig_{i}_winkel_grad": w, f"konfig_{i}_status": "ok",
                               f"konfig_{i}_abtrieb": round(float(e.c_abtrieb), 4),
                               f"konfig_{i}_cp_min": round(float(e.cp_min), 4)})
            if konfig:
                konfig["sweep_konfigurationen"] = len(cfg.sweep_liste())
        except Exception as fehler:
            return {"status": "fehler",
                    "grund": f"Panelverfahren: {type(fehler).__name__}: {fehler}"}

        return {**konfig, 
            "status": "ok",
            "abtrieb": round(float(ergebnis.c_abtrieb), 4),
            # Reibungsfrei ist der Druckwiderstand null (Paradoxon von
            # d'Alembert). Was hier steht, ist der kleinste Druckbeiwert -
            # ein Anhaltspunkt fuer die Belastung der Grenzschicht, kein
            # Widerstand. Deshalb heisst er auch nicht so.
            "cp_min": round(float(ergebnis.cp_min), 4),
            "verfahren": "panelverfahren, reibungsfrei - kein Ersatz fuer CFD",
        }

    def _vorfilter(self, genom: np.ndarray, erbgut: optimize.Erbgut,
                   cfg: Laufkonfiguration) -> str:
        """Liefert den Grund zum Aussortieren, oder einen leeren Text."""
        if not cfg.geometrie_pruefen:
            return ""
        try:
            elemente = erbgut.zu_elementen(genom)
            platziert = wing.assemble(self.dna, elemente, cfg.abtriebsrichtung,
                                      erbgut.main_index)
        except (ValueError, np.linalg.LinAlgError) as fehler:
            return f"Anordnung nicht baubar: {fehler}"

        if cfg.bauraum_pruefen:
            punkte = np.vstack([p.contour for p in platziert])
            space = cfg.bauraum()
            laenge = float(np.ptp(punkte[:, 0]))
            if laenge > space.depth_mm + 1e-6:
                return (f"{laenge:.1f} mm lang, der Bauraum erlaubt "
                        f"{space.depth_mm:.0f} mm")
            hoehe = float(np.ptp(punkte[:, 1]))
            if hoehe > space.height_mm + 1e-6:
                return (f"{hoehe:.0f} mm hoch - bei {cfg.bodenabstand_mm:.0f} mm "
                        f"Bodenabstand ragt er {hoehe - space.height_mm:.0f} mm "
                        f"ueber die Oberkante ({cfg.bauraum_oberkante_mm:.0f} mm)")

        for a, b in zip(platziert, platziert[1:]):
            spalt = wing.slot_gap(a, b)[0]
            if spalt < cfg.min_spalt_mm - 1e-6:
                return (f"Spalt {a.element.name} - {b.element.name} nur "
                        f"{spalt:.2f} mm")
            if cfg.min_verengung > 0.0:
                eintritt, austritt = wing.slot_verengung(a, b)
                if eintritt < cfg.min_verengung * austritt:
                    return (f"Schlitz {a.element.name} - {b.element.name} verengt sich "
                            f"nicht (Eintritt {eintritt:.1f} mm, Austritt {austritt:.1f} mm)")

        # Die Geometriewache des Panelverfahrens faengt gekreuzte Konturen ab.
        try:
            ergebnis = aero.solve(platziert, ground=False, panels_per_side=50)
        except aero.GeometryError as fehler:
            return str(fehler)
        except np.linalg.LinAlgError:
            return "Stroemung nicht loesbar - Geometrie vermutlich entartet"

        if cfg.stroemung_vorfiltern and ergebnis.c_abtrieb <= 0.0:
            return f"erzeugt keinen Abtrieb (cz {ergebnis.c_abtrieb:+.3f})"
        return ""

    # -- Ergebnisse einsammeln -------------------------------------------

    def sammle_ergebnisse(self) -> dict:
        """Liest alle vorhandenen Ergebnisdateien der laufenden Generation."""
        cfg = self.konfiguration
        offen, fertig, gescheitert = [], 0, 0

        for eintrag in self.zustand["population"]:
            if eintrag["status"] in ("fertig", "gescheitert"):
                if eintrag["status"] == "gescheitert":
                    gescheitert += 1
                else:
                    fertig += 1
                continue

            ordner = self.kandidatenordner(int(eintrag["nummer"]))
            if not (ordner / FLAGGE_FERTIG).exists():
                offen.append(int(eintrag["nummer"]))
                continue
            sweep_datei_auswerten(ordner)

            werte = lies_ergebnis(ordner / ERGEBNISDATEI) \
                if (ordner / ERGEBNISDATEI).exists() else {}
            status = str(werte.get("status", "")).lower()
            if status != "ok":
                eintrag["status"] = "gescheitert"
                eintrag["grund"] = str(werte.get("grund", status or "kein status"))
                eintrag["werte"] = werte
                gescheitert += 1
                continue

            try:
                wert = rechne_ziel(cfg.zielgroesse, werte)
                verletzt, verstoss = self._bedingungen_pruefen(cfg, werte)
            except ZielFehler as fehler:
                eintrag["status"] = "gescheitert"
                eintrag["grund"] = str(fehler)
                eintrag["werte"] = werte
                gescheitert += 1
                continue

            eintrag["status"] = "fertig"
            eintrag["werte"] = werte
            eintrag["guete"] = wert if cfg.richtung == "maximieren" else -wert
            # Ein Kandidat, der eine Nebenbedingung reisst, ist NICHT
            # gescheitert - seine Zahlen sind gueltig und er bleibt im
            # Wettbewerb. Er steht nur hinter allen Zulaessigen.
            eintrag["zulaessig"] = not verletzt
            eintrag["verstoss"] = verstoss
            eintrag["verletzt"] = verletzt
            fertig += 1

        self.speichern()
        return {"offen": offen, "fertig": fertig, "gescheitert": gescheitert}

    # -- Herkunft ---------------------------------------------------------

    @staticmethod
    def kennung(generation: int, nummer: int) -> str:
        """Kurzname eines Kandidaten: G03-K07.

        Kurz genug fuer eine Diagrammbeschriftung, eindeutig ueber den
        ganzen Lauf, und in der Reihenfolge sortierbar.
        """
        return f"G{int(generation):02d}-K{int(nummer):02d}"

    @staticmethod
    def _veraenderte_gene(erbgut, vorher: np.ndarray,
                          nachher: np.ndarray) -> list[dict]:
        """Welche Gene die Mutation getroffen hat - mit Klartextnamen."""
        geaendert = np.flatnonzero(np.abs(nachher - vorher) > 1e-12)
        liste = []
        for i in geaendert:
            element, groesse, einheit = optimize.gen_bezeichnung(erbgut, int(i))
            liste.append({
                "gen": int(i), "element": element, "groesse": groesse,
                "einheit": einheit,
                "vorher": float(vorher[i]), "nachher": float(nachher[i])})
        return liste

    @staticmethod
    def _gen_abstand(erbgut, eltern_genom: np.ndarray,
                     kind: np.ndarray) -> list[dict]:
        """Die drei groessten Unterschiede zum Elternteil.

        Das ist die Antwort auf "was macht diesen Entwurf eigentlich aus?".
        Verglichen wird auf die Spanne jedes Gens normiert - sonst wuerde
        die Sehnenlaenge in Millimetern jede Formaenderung uebertoenen.
        """
        unten, oben = erbgut.bereiche()
        spanne = np.maximum(oben - unten, 1e-9)
        relativ = np.abs(kind - eltern_genom) / spanne
        liste = []
        for i in np.argsort(relativ)[::-1][:3]:
            if relativ[i] < 1e-6:
                break
            element, groesse, einheit = optimize.gen_bezeichnung(erbgut, int(i))
            liste.append({
                "gen": int(i), "element": element, "groesse": groesse,
                "einheit": einheit, "anteil": float(relativ[i]),
                "vorher": float(eltern_genom[i]), "nachher": float(kind[i])})
        return liste

    def herkunft_text(self, nummer: int, herkunft: dict) -> str:
        """Die Herkunft eines Kandidaten als lesbare Datei."""
        kennung = self.kennung(self.generation, nummer)
        art = {"start": "Startpopulation", "elite": "unveraendert uebernommen",
               "kreuzung": "Kreuzung zweier Eltern",
               "kopie": "Kopie eines Elternteils"}.get(
                   herkunft.get("art", ""), herkunft.get("art", "unbekannt"))

        zeilen = [
            "FSE Aero - Herkunft dieses Kandidaten",
            "=" * 60,
            "",
            f"  Kennung      {kennung}",
            f"  Generation   {self.generation}",
            f"  Kandidat     {nummer}",
            f"  entstanden   {art}",
            "",
        ]
        if herkunft.get("nachgezogen"):
            zeilen += [f"  Vorher {herkunft['nachgezogen']} Entwurf/Entwuerfe verworfen, weil sie",
                       "  nicht in den Bauraum passten oder ein Spalt zu eng war.", ""]

        eltern = herkunft.get("eltern") or []
        if eltern:
            zeilen.append("  Eltern")
            for e in eltern:
                zeilen.append(
                    f"    {self.kennung(e['generation'], e['nummer'])}"
                    f"   Guete {e['guete']:9.4f}")
            zeilen.append("")

        def zeile(eintrag: dict, zusatz: str = "") -> str:
            return (f"    {eintrag['element']:<14s} {eintrag['groesse']:<26s}"
                    f"{eintrag['vorher']:9.3f} -> {eintrag['nachher']:9.3f}"
                    f"  {eintrag['einheit']}{zusatz}")

        veraendert = herkunft.get("veraendert") or []
        if veraendert:
            zeilen.append(f"  Danach veraendert (Mutation), "
                          f"{len(veraendert)} Gen(e):")
            zeilen += [zeile(v) for v in veraendert]
            zeilen.append("")
        elif herkunft.get("art") not in ("start", "elite"):
            zeilen += ["  Keine Mutation - nur aus den Eltern gemischt.", ""]

        abstand = herkunft.get("abstand_zum_elternteil") or []
        if abstand:
            zeilen += ["  Was diesen Entwurf ausmacht",
                       "  (groesste Unterschiede zum ersten Elternteil,",
                       "   gemessen am jeweiligen Wertebereich):"]
            zeilen += [zeile(a, f"   ({a['anteil'] * 100:.0f} % der Spanne)")
                       for a in abstand]
            zeilen.append("")

        zeilen += [
            "  Das vollstaendige Erbgut steht in erbgut.json. Daraus laesst",
            "  sich dieser Entwurf jederzeit neu aufbauen, ohne CAD und ohne",
            "  Simulation.",
            "",
        ]
        return "\n".join(zeilen)

    def stammbaum_schreiben(self) -> Path:
        """Alle Kandidaten des Laufs als eine Tabelle.

        Eine Zeile je Kandidat, ueber alle Generationen. Damit laesst sich
        in einer Tabellenkalkulation nachsehen, welcher Zweig etwas
        getaugt hat - und welcher eine Sackgasse war.
        """
        zeilen = ["kennung;generation;kandidat;art;eltern;guete;status;"
                  "zulaessig;verletzt;wichtigste_aenderung"]
        for eintrag in self.zustand.get("stammbaum") or []:
            zeilen.append(";".join(str(eintrag.get(feld, ""))
                                   for feld in ("kennung", "generation",
                                                "kandidat", "art", "eltern",
                                                "guete", "status",
                                                "zulaessig", "verletzt",
                                                "wichtigste_aenderung")))
        pfad = self.ordner / "stammbaum.csv"
        pfad.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        return pfad

    def _stammbaum_ergaenzen(self) -> None:
        """Die gerade bewertete Generation in den Stammbaum uebernehmen."""
        tabelle = self.zustand.setdefault("stammbaum", [])
        bekannt = {z["kennung"] for z in tabelle}
        for eintrag in self.zustand["population"]:
            kennung = self.kennung(self.generation, int(eintrag["nummer"]))
            if kennung in bekannt:
                continue
            herkunft = eintrag.get("herkunft") or {}
            eltern = herkunft.get("eltern") or []
            wichtig = (herkunft.get("abstand_zum_elternteil") or
                       herkunft.get("veraendert") or [])
            tabelle.append({
                "kennung": kennung,
                "generation": self.generation,
                "kandidat": int(eintrag["nummer"]),
                "art": herkunft.get("art", "start"),
                "eltern": "+".join(
                    self.kennung(e["generation"], e["nummer"]) for e in eltern),
                "guete": ("" if eintrag.get("guete") is None
                          else f"{float(eintrag['guete']):.6f}"),
                "status": eintrag["status"],
                "zulaessig": ("" if eintrag["status"] != "fertig"
                              else ("ja" if eintrag.get("zulaessig", True)
                                    else "nein")),
                "verletzt": " + ".join(eintrag.get("verletzt", [])),
                "wichtigste_aenderung": (
                    f"{wichtig[0]['element']} / {wichtig[0]['groesse']}"
                    if wichtig else ""),
            })

    # -- Bestenliste und Stillstand ---------------------------------------

    def _bestenliste_pflegen(self, bewertet: list[dict]) -> None:
        """Haelt ueber den ganzen Lauf hinweg die besten Entwuerfe fest.

        In lauf.json steht sonst nur die laufende Generation; was in
        Generation 7 gut war, waere nach Generation 8 nicht mehr
        auffindbar. Fuer den Abschlussbericht wird aber genau das
        gebraucht - und zwar nicht fuenfmal derselbe Entwurf. Deshalb
        werden zu aehnliche Kandidaten aussortiert: Was sich im Erbgut um
        weniger als MINDESTABSTAND unterscheidet, gilt als derselbe
        Entwurf, und davon bleibt nur der bessere stehen.
        """
        liste = list(self.zustand.get("bestenliste") or [])
        for eintrag in bewertet:
            liste.append({
                "generation": self.generation,
                "nummer": int(eintrag["nummer"]),
                "guete": float(eintrag["guete"]),
                "zulaessig": bool(eintrag.get("zulaessig", True)),
                "verstoss": float(eintrag.get("verstoss", 0.0)),
                "verletzt": list(eintrag.get("verletzt", [])),
                "werte": eintrag.get("werte") or {},
                "erbgut": [float(v) for v in eintrag["genom"]],
                "ordner": str(self.kandidatenordner(int(eintrag["nummer"]))
                              .relative_to(self.ordner)),
            })
        liste.sort(key=self._rang, reverse=True)

        unten, oben = self._erbgut().bereiche()
        spanne = np.maximum(oben - unten, 1e-9)
        wurzel = float(np.sqrt(len(spanne)))

        behalten: list[dict] = []
        for eintrag in liste:
            genom = np.array(eintrag["erbgut"], dtype=float)
            aehnlich = any(
                float(np.linalg.norm(
                    (genom - np.array(v["erbgut"], dtype=float)) / spanne)
                    ) / wurzel < MINDESTABSTAND
                for v in behalten)
            if aehnlich:
                continue
            behalten.append(eintrag)
            if len(behalten) >= BESTENLISTE_GROESSE:
                break
        self.zustand["bestenliste"] = behalten

    @staticmethod
    def _bedingungen_pruefen(cfg: Laufkonfiguration,
                             werte: dict) -> tuple[list[str], float]:
        """Welche Nebenbedingungen ein Kandidat reisst und wie stark."""
        verletzt, summe = [], 0.0
        bedingungen = list(cfg.nebenbedingungen or [])
        if cfg.schwankung_max is not None:
            bedingungen += [f"{k} < {float(cfg.schwankung_max):g}"
                            for k in ("cl_streuung", "cd_streuung") if k in werte]
        # Ziel-Abtrieb des Sweeps (Phi): nutzbarer Abtrieb mindestens das Ziel.
        # Der Verstoss ist dann genau (Ziel - nutzbar) / Ziel.
        # Seit 22.11.2026 zaehlt sweep_abtrieb_bewertung: ohne nutzbaren Winkel
        # um das Ziel kleiner, damit solche Entwuerfe immer hinten liegen.
        groesse = "sweep_abtrieb_bewertung" if isinstance(werte.get("sweep_abtrieb_bewertung"), (int, float)) \
            else "sweep_abtrieb_nutzbar"
        if isinstance(werte.get("sweep_ziel_abtrieb"), (int, float)) \
                and isinstance(werte.get(groesse), (int, float)):
            bedingungen.append(f"{groesse} >= {float(werte['sweep_ziel_abtrieb']):g}")
        for bedingung in bedingungen:
            haelt, verstoss = pruefe_bedingung(bedingung, werte)
            if not haelt:
                verletzt.append(bedingung)
                summe += verstoss
        return verletzt, summe

    @staticmethod
    def _rang(eintrag: dict) -> tuple[int, float]:
        """Sortierschluessel - zulaessig schlaegt unzulaessig, immer.

        Dieselbe Regel wie in optimize.py (nach Deb): Unter allen
        Zulaessigen gewinnt der mit der besten Guete, unter allen
        Unzulaessigen der mit dem kleinsten Verstoss, und jeder
        Zulaessige schlaegt jeden Unzulaessigen.
        """
        if eintrag.get("zulaessig", True):
            return (1, float(eintrag["guete"]))
        return (0, -float(eintrag.get("verstoss", 0.0)))

    @staticmethod
    def _anzeigewert(cfg: Laufkonfiguration, guete: float) -> float:
        """Die Guete zurueck in die Groesse, die in ERGEBNIS.txt stand.

        Beim Minimieren rechnet der Algorithmus intern mit dem negativen
        Wert - sonst muesste er an zwei Stellen wissen, in welche Richtung
        es geht. Fuer die Anzeige wird das wieder umgedreht.
        """
        return float(guete) if cfg.richtung == "maximieren" else -float(guete)

    def _ziel_erreicht(self, cfg: Laufkonfiguration) -> bool:
        """Ist der vorgegebene Zielwert erreicht?"""
        bester = self.zustand.get("bester")
        if bester is None or cfg.zielwert is None:
            return False
        # Ein Zielwert, der nur durch das Reissen einer Nebenbedingung
        # erreicht wurde, ist nicht erreicht.
        if not bester.get("zulaessig", True):
            return False
        wert = self._anzeigewert(cfg, bester["guete"])
        return wert >= cfg.zielwert if cfg.richtung == "maximieren" \
            else wert <= cfg.zielwert

    def _stillstand(self, cfg: Laufkonfiguration) -> str:
        """Hat sich der Beste lange genug nicht mehr bewegt?

        Gemessen wird am Besten ueberhaupt, nicht am Besten der einzelnen
        Generation: Letzterer schwankt, weil jede Generation wuerfelt, und
        wuerde den Abbruch mal zu frueh und mal nie ausloesen.

        Die Verbesserung wird auf den Betrag des Vergleichswerts bezogen,
        damit die Schranke auch dann gilt, wenn die Zielgroesse negativ
        ist - bei 'minimieren' ist die Guete das negative Ergebnis.
        """
        fenster = int(cfg.stillstand_generationen)
        if fenster <= 0:
            return ""
        verlauf = self.zustand.get("verlauf") or []
        if len(verlauf) <= fenster:
            return ""

        fuehrend = np.maximum.accumulate(
            np.array([v["bester"] for v in verlauf], dtype=float))
        jetzt = float(fuehrend[-1])
        damals = float(fuehrend[-1 - fenster])
        bezug = max(abs(damals), abs(jetzt), 1e-9)
        verbesserung = (jetzt - damals) / bezug
        if verbesserung >= cfg.stillstand_schwelle:
            return ""
        return (f"Stillstand - der Beste hat sich ueber {fenster} Generationen "
                f"um {verbesserung * 100:.2f} % verbessert, verlangt waren "
                f"{cfg.stillstand_schwelle * 100:.2f} %")

    # -- Naechste Generation ---------------------------------------------

    def naechste_generation(self) -> dict:
        """Aus den Ergebnissen die naechste Generation zeugen und exportieren."""
        cfg = self.konfiguration
        stand = self.sammle_ergebnisse()
        if stand["offen"]:
            raise RuntimeError(
                f"Generation {self.generation} ist noch nicht fertig - es fehlen "
                f"die Kandidaten {stand['offen']}")

        bewertet = [k for k in self.zustand["population"]
                    if k["status"] == "fertig" and k["guete"] is not None]
        if not bewertet:
            raise RuntimeError(
                f"Generation {self.generation}: kein einziger Kandidat wurde "
                "erfolgreich bewertet. Ergebnisdateien und Vorfilter pruefen.")

        bewertet.sort(key=self._rang, reverse=True)
        beste = bewertet[0]
        zulaessige = [k for k in bewertet if k.get("zulaessig", True)]
        self.zustand["verlauf"].append({
            "generation": self.generation,
            "bester": beste["guete"],
            "mittel": float(np.mean([k["guete"] for k in bewertet])),
            "bewertet": len(bewertet),
            "gescheitert": stand["gescheitert"],
            "unzulaessig": len(bewertet) - len(zulaessige),
        })
        # Auch hier zaehlt erst die Zulaessigkeit: Ein unzulaessiger
        # Entwurf mit mehr Abtrieb darf den Besten nicht verdraengen.
        if (self.zustand["bester"] is None
                or self._rang(beste) > self._rang(self.zustand["bester"])):
            self.zustand["bester"] = {
                "generation": self.generation, "nummer": beste["nummer"],
                "guete": beste["guete"], "werte": beste["werte"],
                "zulaessig": beste.get("zulaessig", True),
                "verstoss": beste.get("verstoss", 0.0),
                "verletzt": beste.get("verletzt", []),
                "erbgut": beste["genom"]}
        self._bestenliste_pflegen(bewertet)
        self._stammbaum_ergaenzen()
        self.stammbaum_schreiben()

        # Zwei Gruende aufzuhoeren: Das Kontingent ist aufgebraucht, oder es
        # tut sich nichts mehr. Der zweite ist der wichtigere - er spart
        # Rechenzeit, die sonst nichts mehr einbringt.
        grund = ""
        if cfg.zielwert is not None and self._ziel_erreicht(cfg):
            bester = self.zustand["bester"]
            grund = (f"Zielwert erreicht - {cfg.zielgroesse} = "
                     f"{self._anzeigewert(cfg, bester['guete']):.4f}, "
                     f"verlangt waren {cfg.zielwert:.4f} "
                     f"({self.kennung(bester['generation'], bester['nummer'])})")
        elif self.generation >= cfg.generationen:
            grund = f"alle {cfg.generationen} Generationen gerechnet"
        else:
            grund = self._stillstand(cfg)

        if grund:
            self.zustand["abgeschlossen"] = datetime.now().isoformat(timespec="seconds")
            self.zustand["abbruchgrund"] = grund
            self.speichern()
            dateien = self.abschlussbericht()
            return {"fertig": True, "generation": self.generation,
                    "grund": grund, "bericht": [str(p) for p in dateien]}

        erbgut = self._erbgut()
        unten, oben = erbgut.bereiche()
        rng = np.random.default_rng(cfg.zufallszahl + self.generation)
        rate = 1.0 / erbgut.laenge

        # Bewertung.rang kennt dieselbe Regel - damit waehlt auch das
        # Turnier Zulaessige vor Unzulaessigen aus.
        eltern = [optimize.Bewertung(
            genom=np.array(k["genom"], dtype=float),
            guete=float(k["guete"]),
            zulaessig=bool(k.get("zulaessig", True)),
            strafen=({"nebenbedingung": float(k.get("verstoss", 0.0))}
                     if not k.get("zulaessig", True) else {}),
            nummer=int(k["nummer"])) for k in bewertet]

        vorige = self.generation
        naechste: list[np.ndarray] = []
        herkuenfte: list[dict] = []

        # Die Elite kommt unveraendert durch - unveraendert heisst auch:
        # ohne Mutation. Sonst waere sie keine Sicherung gegen Rueckschritt.
        for k in bewertet[:cfg.elite]:
            naechste.append(np.array(k["genom"], dtype=float))
            herkuenfte.append({
                "art": "elite",
                "eltern": [{"generation": vorige, "nummer": int(k["nummer"]),
                            "guete": float(k["guete"])}],
                "veraendert": []})

        groesse = min(cfg.turniergroesse, len(eltern))
        while len(naechste) < cfg.population:
            for versuch in range(NACHZIEHEN_MAX + 1):
                a = optimize._turnier(eltern, rng, groesse)
                b = optimize._turnier(eltern, rng, groesse)
                # Beide Turniere laufen unabhaengig, also kann zweimal derselbe
                # gewinnen - besonders, wenn einer deutlich fuehrt. Sich selbst
                # zu kreuzen bringt aber keine Mischung, sondern nur ein
                # bisschen Rauschen, und im Stammbaum steht dann die
                # ratlosmachende Zeile "G02-K05 + G02-K05". Also ein paar
                # Versuche fuer einen anderen Partner - und wenn es den nicht
                # gibt, bleibt es eine Kopie und heisst auch so.
                for _ in range(3):
                    if b.nummer != a.nummer or len(eltern) < 2:
                        break
                    b = optimize._turnier(eltern, rng, groesse)
                gekreuzt = (rng.random() < cfg.kreuzungsrate
                            and b.nummer != a.nummer)
                kind = (optimize._kreuzen(a.genom, b.genom, rng) if gekreuzt
                        else a.genom.copy())
                # Vor der Mutation merken, um danach sagen zu koennen, WAS sie
                # getroffen hat. Der Algorithmus selbst braucht das nicht - der
                # Mensch, der spaeter vor dem Ergebnis sitzt, schon.
                vor_mutation = kind.copy()
                kind = optimize._mutieren(kind, unten, oben, rate, cfg.mutationsweite, rng)
                kind = np.clip(kind, unten, oben)
                # Passt das Kind nicht (zu lang, zu hoch, Spalt zu eng),
                # gleich ein neues zeugen statt einen Platz zu verschenken.
                if (not cfg.nachziehen or versuch == NACHZIEHEN_MAX
                        or not self._vorfilter(kind, erbgut, cfg)):
                    break

            beteiligt = [a, b] if gekreuzt else [a]
            herkuenfte.append({
                "art": "kreuzung" if gekreuzt else "kopie",
                "eltern": [{"generation": vorige, "nummer": e.nummer,
                            "guete": float(e.guete)} for e in beteiligt],
                "veraendert": self._veraenderte_gene(erbgut, vor_mutation, kind),
                "abstand_zum_elternteil": self._gen_abstand(
                    erbgut, a.genom, kind),
                **({"nachgezogen": versuch} if versuch else {})})
            naechste.append(kind)

        self.zustand["generation"] = self.generation + 1
        self.zustand["population"] = [
            asdict(Kandidat(nummer=i + 1, genom=[float(v) for v in g],
                            herkunft=h))
            for i, (g, h) in enumerate(zip(naechste, herkuenfte))]
        self.speichern()
        gezaehlt = self.exportiere_generation()
        return {"fertig": False, "generation": self.generation, **gezaehlt}

    # -- Abschluss --------------------------------------------------------

    def abschlussbericht(self, ordner: str | Path | None = None) -> list[Path]:
        """Was am Ende eines Laufs uebrig bleibt - in einem Ordner.

        Bis hierher hinterlaesst ein Lauf nur lauf.json und ein paar
        hundert Kandidatenordner. Wer den Lauf nicht selbst gestartet hat,
        findet darin nicht heraus, was herausgekommen ist. Deshalb wird am
        Schluss ein Ordner geschrieben, der genau das beantwortet:

            bericht.txt        was gelaufen ist, im Klartext
            abschluss.json     dasselbe zum Weiterrechnen
            verlauf.png        ob der Lauf konvergiert ist
            bestenliste.png    die besten Entwuerfe nebeneinander
            platz_1 .. platz_5 jeder davon fertig exportiert,
                               mit Punktdateien fuers CAD und STEP

        Der Bericht entsteht auch dann, wenn die Diagramme scheitern oder
        der CAD-Kern fehlt - er ist das Wichtigste und darf nicht an einem
        fehlenden Paket haengen.
        """
        from . import export

        ziel = Path(ordner) if ordner else self.ordner / ABSCHLUSSORDNER
        ziel.mkdir(parents=True, exist_ok=True)
        cfg = self.konfiguration
        erbgut = self._erbgut()
        liste = list(self.zustand.get("bestenliste") or [])
        geschrieben: list[Path] = []
        klagen: list[str] = []

        # -- Die Besten wieder aufbauen und ausgeben ----------------------
        konturen = []
        gezeigt = []
        for platz, eintrag in enumerate(liste, start=1):
            genom = np.array(eintrag["erbgut"], dtype=float)
            try:
                elemente = erbgut.zu_elementen(genom)
                platziert = wing.assemble(self.dna, elemente, cfg.abtriebsrichtung,
                                          erbgut.main_index)
            except Exception as fehler:      # ein Ausreisser kostet nicht den Bericht
                klagen.append(f"Platz {platz} liess sich nicht aufbauen: {fehler}")
                continue
            konturen.append(platziert)
            gezeigt.append(eintrag)

            unterordner = ziel / f"platz_{platz}"
            try:
                export.export_all(platziert, cfg.bauraum(), unterordner,
                                  inverted=cfg.abtriebsrichtung,
                                  main_index=erbgut.main_index,
                                  points_per_side=cfg.punkte_je_seite)
                solidworks.export_solidworks(
                    platziert, unterordner, main_index=erbgut.main_index,
                    inverted=cfg.abtriebsrichtung, anzahl=cfg.punkte_je_seite,
                    verteilung=cfg.verteilung,
                    generation=int(eintrag["generation"]),
                    kandidat=int(eintrag["nummer"]),
                    bodenabstand_mm=cfg.bodenabstand_mm)
                eintrag["ausgabe"] = unterordner.name
                geschrieben.append(unterordner)
            except Exception as fehler:
                klagen.append(f"Platz {platz} liess sich nicht exportieren: {fehler}")

        # -- Diagramme ----------------------------------------------------
        try:
            from . import plots
            if self.zustand.get("verlauf"):
                geschrieben.append(
                    plots.plot_schleifenverlauf(self.zustand, ziel / "verlauf.png"))
            if gezeigt:
                geschrieben.append(
                    plots.plot_schleifenbeste(gezeigt, konturen,
                                              ziel / "bestenliste.png"))
        except Exception as fehler:
            klagen.append(f"Die Diagramme fehlen: {fehler}")

        # -- Bericht ------------------------------------------------------
        text = self._berichtstext(cfg, liste, klagen)
        pfad = ziel / "bericht.txt"
        pfad.write_text(text, encoding="utf-8")
        geschrieben.insert(0, pfad)

        daten = {
            "programm": "FSE Aero",
            "lauf": str(self.ordner),
            "begonnen": self.zustand.get("begonnen"),
            "abgeschlossen": self.zustand.get("abgeschlossen"),
            "abbruchgrund": self.zustand.get("abbruchgrund", ""),
            "konfiguration": self.zustand["konfiguration"],
            "hauptelement": self.zustand["hauptelement"],
            "namen": self.zustand["namen"],
            "generationen": len(self.zustand.get("verlauf") or []),
            "verlauf": self.zustand.get("verlauf") or [],
            "bester": self.zustand.get("bester"),
            "bestenliste": liste,
            "hinweise": klagen,
        }
        json_pfad = ziel / "abschluss.json"
        json_pfad.write_text(json.dumps(daten, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
        geschrieben.insert(1, json_pfad)

        self.zustand["abschluss"] = str(ziel)
        self.speichern()
        return geschrieben

    def _berichtstext(self, cfg: Laufkonfiguration, liste: list[dict],
                      klagen: list[str]) -> str:
        verlauf = self.zustand.get("verlauf") or []
        bewertungen = sum(int(v["bewertet"]) for v in verlauf)
        ausfaelle = sum(int(v["gescheitert"]) for v in verlauf)
        grund = self.zustand.get("abbruchgrund", "noch nicht abgeschlossen")

        zeilen = [
            "FSE Aero - Abschlussbericht eines Schleifenlaufs",
            "=" * 66,
            "",
            f"Ordner            {self.ordner}",
            f"Begonnen          {self.zustand.get('begonnen', '?')}",
            f"Abgeschlossen     {self.zustand.get('abgeschlossen', '-')}",
            f"Ende              {grund}",
            "",
            f"{cfg.elemente} Element(e), davon {cfg.slats} Slat(s), "
            f"{'Abtrieb' if cfg.abtriebsrichtung else 'Auftrieb'}",
            f"Population        {cfg.population} je Generation",
            f"Generationen      {len(verlauf)} gerechnet "
            f"(hoechstens {cfg.generationen})",
            f"Zielgroesse       '{cfg.zielgroesse}' ({cfg.richtung})",
            *([f"Nebenbedingung    {b}" for b in cfg.nebenbedingungen]
              or ["Nebenbedingungen  keine"]),
            f"Bewertungen       {bewertungen} gelungen, {ausfaelle} ausgefallen",
            "",
        ]

        if verlauf:
            fuehrend = np.maximum.accumulate(
                np.array([v["bester"] for v in verlauf], dtype=float))
            zeilen += [
                "Verlauf der Guete",
                "-" * 66,
                f"  Generation 1      {fuehrend[0]:12.4f}",
                f"  Generation {len(verlauf):<6d} {fuehrend[-1]:12.4f}",
            ]
            bezug = max(abs(float(fuehrend[0])), 1e-9)
            zeilen.append(
                f"  Gewonnen          {(fuehrend[-1] - fuehrend[0]) / bezug * 100:+11.1f} %"
                "   gegenueber der ersten Generation")
            zeilen.append("")
            zeilen.append("  Gen    bester      mittel   bewertet  gescheitert")
            for v in verlauf:
                zeilen.append(f"  {v['generation']:3d}  {v['bester']:10.4f}  "
                              f"{v['mittel']:10.4f}   {v['bewertet']:6d}  "
                              f"{v['gescheitert']:10d}")
            zeilen.append("")

        if liste:
            zeilen += ["Bestenliste", "-" * 66]
            for platz, eintrag in enumerate(liste, start=1):
                kern = kernwerte_text(eintrag.get("werte") or {})
                zeilen.append(
                    f"  Platz {platz}   Guete {eintrag['guete']:10.4f}   "
                    f"Generation {eintrag['generation']}, "
                    f"Kandidat {eintrag['nummer']}"
                    + ("" if eintrag.get("zulaessig", True)
                       else "   ! UNZULAESSIG"))
                if not eintrag.get("zulaessig", True):
                    zeilen.append("            verletzt: "
                                  + ", ".join(eintrag.get("verletzt", [])))
                if kern:
                    zeilen.append("            " + kern)
                zeilen.append(f"            Rohdaten  {eintrag.get('ordner', '?')}")
                if eintrag.get("ausgabe"):
                    zeilen.append(f"            Export    {eintrag['ausgabe']}/")
            zeilen.append("")
            zeilen += [
                "Die Entwuerfe auf dieser Liste unterscheiden sich im Erbgut um",
                f"mindestens {MINDESTABSTAND * 100:.0f} % der Gesamtspanne - es sind also "
                "wirklich verschiedene",
                "Entwuerfe und nicht fuenfmal derselbe mit einem Millimeter Unterschied.",
                "",
            ]
        else:
            zeilen += ["Bestenliste", "-" * 66,
                       "  leer - es wurde kein Kandidat erfolgreich bewertet.", ""]

        zeilen += [
            "Was jetzt zu tun ist",
            "-" * 66,
            "  1. verlauf.png ansehen: Laeuft die dicke Linie am Ende waagerecht,",
            "     hat der Lauf gefunden, was mit diesen Grenzen zu finden war.",
            "     Steigt sie noch, war der Abbruch zu frueh - mit groesserem",
            "     --generationen oder kleinerem stillstand_schwelle noch einmal.",
            "  2. bestenliste.png ansehen und entscheiden, welcher Entwurf gebaut",
            "     wird. Die Zahlen daneben kommen aus der Simulation, nicht aus",
            "     dem Panelverfahren.",
            "  3. Der zugehoerige Ordner platz_N enthaelt alles fuers CAD:",
            "     die Punktdateien fuers Makro und die fertige STEP.",
            "",
        ]
        if klagen:
            zeilen += ["Anmerkungen", "-" * 66]
            zeilen += [f"  - {k}" for k in klagen]
            zeilen.append("")
        return "\n".join(zeilen) + "\n"

    # -- Anzeige ---------------------------------------------------------

    def status(self) -> str:
        cfg = self.konfiguration
        stand = self.sammle_ergebnisse()
        zeilen = [
            f"Lauf in {self.ordner}",
            f"Generation {self.generation} von {cfg.generationen}",
            f"{cfg.elemente} Element(e), Population {cfg.population}, "
            f"Zielgroesse '{cfg.zielgroesse}' ({cfg.richtung})",
            "",
            f"  bewertet     {stand['fertig']:3d}",
            f"  gescheitert  {stand['gescheitert']:3d}",
            f"  offen        {len(stand['offen']):3d}"
            + (f"   {stand['offen']}" if stand["offen"] else ""),
        ]
        if cfg.nebenbedingungen:
            zeilen += ["", "Nebenbedingungen:"]
            zeilen += [f"  {b}" for b in cfg.nebenbedingungen]
        if self.zustand.get("bester"):
            b = self.zustand["bester"]
            zeilen += ["", f"Bester bisher: Generation {b['generation']}, "
                           f"Kandidat {b['nummer']}, Guete {b['guete']:.4f}"]
            if not b.get("zulaessig", True):
                zeilen.append(f"  ! verletzt: {', '.join(b.get('verletzt', []))}"
                              f"   (noch kein zulaessiger Entwurf gefunden)")
        if self.zustand.get("abgeschlossen"):
            zeilen += ["", f"Abgeschlossen am {self.zustand['abgeschlossen']}",
                       f"Grund: {self.zustand.get('abbruchgrund', 'unbekannt')}"]
            if self.zustand.get("abschluss"):
                zeilen.append(f"Abschlussbericht: {self.zustand['abschluss']}")
        if self.zustand["verlauf"]:
            zeilen += ["", "Verlauf:"]
            for v in self.zustand["verlauf"][-10:]:
                zeilen.append(f"  Gen {v['generation']:3d}  bester "
                              f"{v['bester']:9.4f}   mittel {v['mittel']:9.4f}   "
                              f"bewertet {v['bewertet']:3d}, "
                              f"gescheitert {v['gescheitert']:3d}")
        return "\n".join(zeilen)
