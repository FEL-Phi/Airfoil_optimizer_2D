"""
Reiter "Neuer Lauf" im AeroTool (19.11.2026, Wunsch Marco): einen Lauf mit
Phis Framework einstellen, die erste Generation ansehen und einzelne
Entwuerfe austauschen, starten, beobachten und abbrechen - alles in einem
Fenster. Die Arbeit macht fse_aero.dd_lauf; hier ist nur die Oberflaeche.

Schritte auf der Seite:
  1  Einstellungen (links)  ->  "Anlegen und Startgeneration erzeugen"
  2  Vorschau (Mitte): jeden Entwurf anklicken, neu wuerfeln, durch den
     Startentwurf oder einen schon gerechneten Fluegel ersetzen
  3  "Lauf starten" - eigenes Fenster, das AeroTool darf zu sein
  4  Fortschritt, Restzeit, Protokoll; "Abbrechen", "Ergebnisse ansehen"
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import dd_lauf

MINUTEN_JE_KANDIDAT = 36          # Erfahrung Lauf v3 (19.11.2026, 4 Kerne)


def _panel(objektname="panel"):
    w = QWidget(objectName=objektname)
    w.setAttribute(Qt.WA_StyledBackground, True)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    return w, lay


def _zahl(minimum, maximum, wert, stellen=1, schritt=1.0):
    s = QDoubleSpinBox()
    s.setRange(minimum, maximum)
    s.setDecimals(stellen)
    s.setSingleStep(schritt)
    s.setValue(wert)
    s.setFixedWidth(74)
    return s


def _ganz(minimum, maximum, wert):
    s = QSpinBox()
    s.setRange(minimum, maximum)
    s.setValue(wert)
    s.setFixedWidth(74)
    return s


class LizenzDialog(QDialog):
    """Power-on-Demand-Schluessel eintragen (Wunsch Marco 19.11.2026).

    Gespeichert wird NUR auf diesem Rechner (dd_lauf.lizenz_datei(),
    %USERPROFILE%\\FSE_Testlauf\\lizenz_podkey.txt) - dieselbe Datei, die die
    Schritt-Dateien lesen. Angezeigt werden nur die letzten 4 Zeichen; der
    Schluessel steht nie im Protokoll, in einer Config oder im SharePoint."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lizenzen (Power-on-Demand)")
        self.setMinimumWidth(560)
        self.eintraege = list(dd_lauf.lizenzen())
        l = QVBoxLayout(self)
        l.setContentsMargins(20, 18, 20, 16)
        l.setSpacing(10)
        info = QLabel("Die Schlüssel werden nur auf diesem Rechner gespeichert, nicht im "
                      f"SharePoint:\n{dd_lauf.lizenz_datei()}\n\n„Gleichzeitig“ heißt, wie viele "
                      "Rechnungen ein Schlüssel zur selben Zeit tragen darf (meist 1). Das Tool "
                      "verteilt die Rechnungen selbst auf die Schlüssel.", objectName="leise")
        info.setWordWrap(True)
        l.addWidget(info)
        self.liste = QVBoxLayout()
        self.liste.setSpacing(6)
        l.addLayout(self.liste)
        neu = QHBoxLayout()
        self.feld = QLineEdit()
        self.feld.setEchoMode(QLineEdit.Password)
        self.feld.setPlaceholderText("Neuer Schlüssel – einfügen mit Strg+V")
        neu.addWidget(self.feld, 1)
        self.anzahl = _ganz(1, 64, 1)
        self.anzahl.setToolTip("Rechnungen gleichzeitig mit diesem Schlüssel")
        neu.addWidget(QLabel("gleichzeitig", objectName="leise"))
        neu.addWidget(self.anzahl)
        dazu = QPushButton("Hinzufügen")
        dazu.clicked.connect(self._dazu)
        self.feld.returnPressed.connect(self._dazu)
        neu.addWidget(dazu)
        l.addLayout(neu)
        self.meldung = QLabel("", objectName="leise")
        l.addWidget(self.meldung)
        knoepfe = QHBoxLayout()
        knoepfe.addStretch(1)
        ab = QPushButton("Abbrechen")
        ab.clicked.connect(self.reject)
        ok = QPushButton("Speichern", objectName="primaer")
        ok.clicked.connect(self._speichern)
        knoepfe.addWidget(ab)
        knoepfe.addWidget(ok)
        l.addLayout(knoepfe)
        self._zeigen()

    def _zeigen(self):
        while self.liste.count():
            it = self.liste.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        if not self.eintraege:
            self.liste.addWidget(QLabel("Noch kein Schlüssel eingetragen.", objectName="leise"))
        for i, (schluessel, anzahl) in enumerate(self.eintraege):
            zeile = QWidget(objectName="transparent")
            zl = QHBoxLayout(zeile)
            zl.setContentsMargins(0, 0, 0, 0)
            zl.addWidget(QLabel(f"Schlüssel {i + 1}:  {dd_lauf.verdeckt(schluessel)}"), 1)
            n = _ganz(1, 64, int(anzahl))
            n.valueChanged.connect(lambda v, i=i: self._anzahl(i, v))
            zl.addWidget(QLabel("gleichzeitig", objectName="leise"))
            zl.addWidget(n)
            weg = QPushButton("Entfernen")
            weg.clicked.connect(lambda _=False, i=i: self._weg(i))
            zl.addWidget(weg)
            self.liste.addWidget(zeile)

    def _anzahl(self, i, v):
        self.eintraege[i] = (self.eintraege[i][0], int(v))

    def _weg(self, i):
        del self.eintraege[i]
        self._zeigen()

    def _dazu(self):
        schluessel = "".join(self.feld.text().split())
        if len(schluessel) < 6:
            self.meldung.setText("Das ist zu kurz für einen Schlüssel.")
            return
        if any(s == schluessel for s, _n in self.eintraege):
            self.meldung.setText("Diesen Schlüssel gibt es schon.")
            return
        self.eintraege.append((schluessel, self.anzahl.value()))
        self.feld.clear()
        self.meldung.setText("")
        self._zeigen()

    def _speichern(self):
        if self.feld.text().strip():
            self._dazu()
        try:
            dd_lauf.lizenzen_speichern(self.eintraege)
        except (ValueError, OSError) as fehler:
            self.meldung.setText(f"Nicht gespeichert: {fehler}")
            return
        self.accept()


class _Bereich(QWidget):
    """von ... bis ..."""

    def __init__(self, von, bis, minimum=-90.0, maximum=90.0, einheit=""):
        super().__init__(objectName="transparent")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.von = _zahl(minimum, maximum, von)
        self.bis = _zahl(minimum, maximum, bis)
        lay.addWidget(self.von)
        lay.addWidget(QLabel("bis", objectName="leise"))
        lay.addWidget(self.bis)
        if einheit:
            lay.addWidget(QLabel(einheit, objectName="leise"))
        lay.addStretch(1)

    def wert(self):
        return (float(self.von.value()), float(self.bis.value()))

    def setzen(self, paar):
        self.von.setValue(float(paar[0]))
        self.bis.setValue(float(paar[1]))


class _Ziehen(QThread):
    """Zieht die Startgeneration im Hintergrund (je Entwurf bis 2000 Versuche)."""
    fortschritt = Signal(int, int)
    fertig = Signal(object)
    fehler = Signal(str)

    def __init__(self, sg: dd_lauf.Startgeneration, plaetze: list[int] | None = None):
        super().__init__()
        self.sg, self.plaetze = sg, plaetze

    def run(self):
        try:
            if self.plaetze is None:
                neu = [self.sg.startentwurf()]
                self.fortschritt.emit(1, self.sg.anzahl)
                for i in range(1, self.sg.anzahl):
                    neu.append(self.sg.eintrag(i))        # V13: Literatur, dann Zufall
                    self.fortschritt.emit(i + 1, self.sg.anzahl)
                self.fertig.emit(neu)
            else:
                ergebnis = {}
                for k, p in enumerate(self.plaetze):
                    # "alle neu": Literatur-Plaetze bleiben Literatur (neue Form);
                    # ein einzelner Platz wird Zufall
                    ergebnis[p] = (self.sg.eintrag(p) if len(self.plaetze) > 1
                                   else self.sg.zufall())
                    self.fortschritt.emit(k + 1, len(self.plaetze))
                self.fertig.emit(ergebnis)
        except Exception as e:          # noqa: BLE001 - in der Oberflaeche zeigen
            self.fehler.emit(f"{type(e).__name__}: {e}")


class LaufSeite(QWidget):
    """Reiter "Neuer Lauf"."""
    ergebnisse_ansehen = Signal(object)        # Path des Laufordners

    def __init__(self, farben, einst):
        super().__init__(objectName="transparent")
        self._farben = farben                  # Funktion -> theme.Farben
        self.einst = einst
        self.projekt: Path | None = None
        self.sg: dd_lauf.Startgeneration | None = None
        self.gewaehlt = 0
        self._arbeiter = None
        self._zellen = []                      # (Achse, Index)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(self._einstellungen(), 0)
        mitte, ml = _panel()
        kopf_sg = QLabel("STARTGENERATION  ·  ERST ANSEHEN, DANN STARTEN", objectName="abschnitt")
        kopf_sg.setWordWrap(True)
        ml.addWidget(kopf_sg)
        self._vorschau_bauen(ml)
        lay.addWidget(mitte, 1)
        lay.addWidget(self._lauf_panel(), 0)

        self.uhr = QTimer(self)
        self.uhr.setInterval(10_000)
        self.uhr.timeout.connect(self.aktualisieren)
        self._projekte_fuellen()

    # -- links: Einstellungen ---------------------------------------------
    def _einstellungen(self):
        w, l = _panel()
        w.setMinimumWidth(300)                 # kleine Bildschirme: schmaler, Inhalt rollt
        w.setMaximumWidth(450)
        l.addWidget(QLabel("1  ·  EINSTELLUNGEN", objectName="abschnitt"))
        rollen = QScrollArea()
        rollen.setWidgetResizable(True)
        rollen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        innen = QWidget(objectName="transparent")
        f = QFormLayout(innen)
        f.setContentsMargins(0, 0, 6, 0)
        f.setVerticalSpacing(8)
        f.setLabelAlignment(Qt.AlignLeft)
        # kleine Bildschirme: passt Beschriftung + Feld nicht nebeneinander,
        # steht die Beschriftung ueber dem Feld
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        e = dd_lauf.Einstellungen()

        self.projektwahl = QComboBox(objectName="schmal")
        self.projektwahl.setMinimumWidth(0)
        self.projektwahl.currentIndexChanged.connect(self._projekt_gewaehlt)
        f.addRow("Projekt", self.projektwahl)
        self.name = QLineEdit("Frontfluegel_v4")
        self.name.setPlaceholderText("Name des neuen Projekts")
        f.addRow("Neuer Name", self.name)

        self.elemente = _ganz(2, 5, e.elemente)
        self.slats = _ganz(0, 1, e.slats)
        zeile = QWidget(objectName="transparent")
        zl = QHBoxLayout(zeile)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.addWidget(self.elemente)
        zl.addWidget(QLabel("davon Slats", objectName="leise"))
        zl.addWidget(self.slats)
        zl.addStretch(1)
        f.addRow("Elemente", zeile)
        # V3 (Entscheidung Marco 23.11.2026): Pareto-Lauf ohne Latte als Vorgabe
        self.optimierung = QComboBox(objectName="schmal")
        self.optimierung.setMinimumWidth(120)          # nicht zu "I" zusammendruecken
        self.optimierung.addItem("Pareto: Abtrieb und Widerstand", "pareto")
        self.optimierung.addItem("Ziel-c_L, Widerstand klein (bis 23.11.)", "ziel")
        self.optimierung.setToolTip(
            "Pareto (V3, 23.11.2026): NSGA-II sucht die ganze Reihe der besten Kompromisse "
            "aus Abtrieb und Widerstand; den Punkt wählst du danach mit Lap-Sim und Balance. "
            "Jeder Flügel zählt mit seinem nutzbaren Winkel mit dem meisten Abtrieb.")
        self.ziel = _zahl(0.1, 20.0, e.ziel_cl, 2, 0.1)
        self.ziel.setToolTip("Nur bei „Ziel-c_L“: mindestens so viel Abtrieb (1 m² je Meter).")
        self.untergrenze = _zahl(0.0, 20.0, e.pareto_untergrenze, 2, 0.1)
        self.untergrenze.setSpecialValueText("aus")
        self.untergrenze.setToolTip("Nur bei Pareto: Untergrenze für c_L (1 m² je Meter); "
                                    "0 = aus (Entscheidung Marco: ohne Latte).")
        oz = QWidget(objectName="transparent")
        ozl = QHBoxLayout(oz)
        ozl.setContentsMargins(0, 0, 0, 0)
        ozl.addWidget(self.optimierung)
        self.ziel_text = QLabel("c_L", objectName="leise")
        ozl.addWidget(self.ziel_text)
        ozl.addWidget(self.ziel)
        self.untergrenze_text = QLabel("Untergrenze c_L", objectName="leise")
        ozl.addWidget(self.untergrenze_text)
        ozl.addWidget(self.untergrenze)
        ozl.addStretch(1)
        f.addRow("Optimierung", oz)
        self.optimierung.currentIndexChanged.connect(self._optimierung_zeigen)
        i = self.optimierung.findData(e.optimierung)
        self.optimierung.setCurrentIndex(max(i, 0))
        self._optimierung_zeigen()
        self.winkel = QLineEdit(" ".join(f"{w:g}" for w in e.winkel))
        self.winkel.setToolTip("Anstellwinkel des ganzen Flügels, mit Leerzeichen getrennt. "
                               "0 muss dabei sein.")
        f.addRow("Sweep-Winkel [°]", self.winkel)
        self.hoehe_je_winkel = QComboBox(objectName="schmal")
        self.hoehe_je_winkel.setMinimumWidth(0)
        self.hoehe_je_winkel.addItem("tiefster Punkt bleibt auf dem Bodenabstand", "tiefster_punkt")
        self.hoehe_je_winkel.addItem("reine Drehung um die Nase (bis 23.11.)", "nase")
        self.hoehe_je_winkel.setToolTip(
            "Seit 23.11.2026 (V2): Jeder Winkel wird so gerechnet, wie der Flügel eingebaut "
            "würde - tiefster Punkt auf dem Bodenabstand. Bei -6° würde die reine Drehung um "
            "die Nase den Flügel sonst bis unter 30 mm absenken.")
        f.addRow("Höhe je Winkel", self.hoehe_je_winkel)
        self.bodenabstand = _zahl(30.0, 150.0, e.bodenabstand_mm, 0, 5.0)
        self.bodenabstand.setSuffix(" mm")
        self.bodenabstand.setToolTip(
            "Tiefster Punkt über der Straße in der Simulation (Standard 45 mm wie bisher). "
            "Nur ändern, wenn ihr euch auf eine andere Höhe geeinigt habt.")
        f.addRow("Bodenabstand", self.bodenabstand)

        self.population = _ganz(2, 200, e.population)
        self.kinder = _ganz(1, 200, e.kinder)
        self.generationen = _ganz(0, 200, e.generationen)
        self.seed = _ganz(0, 999_999, e.seed)
        for s in (self.population, self.kinder, self.generationen):
            s.valueChanged.connect(self._aufwand)
        f.addRow("Startgeneration", self.population)
        f.addRow("Kinder je Generation", self.kinder)
        f.addRow("Generationen", self.generationen)
        f.addRow("Zufallszahl (Seed)", self.seed)
        self.aufwand = QLabel("", objectName="leise")
        f.addRow("", self.aufwand)

        f.addRow(QLabel("GRENZEN", objectName="abschnitt"))
        self.relativ = QCheckBox("Winkel relativ zum Nachbarn")
        self.relativ.setChecked(True)
        self.relativ.setToolTip("Jeder Flap steht um den angegebenen Bereich steiler als das "
                                "Element davor - jeder Entwurf ist eine Kaskade.")
        f.addRow("", self.relativ)
        self.b_haupt = _Bereich(*e.haupt_winkel, einheit="°")
        self.b_flap = _Bereich(*e.flap_winkel, einheit="°")
        self.b_slat = _Bereich(*e.slat_winkel, einheit="°")
        self.b_spalt = _Bereich(*e.spalt_mm, minimum=0.5, maximum=100.0, einheit="mm")
        self.b_overlap = _Bereich(*e.overlap_mm, minimum=-100.0, maximum=100.0, einheit="mm")
        f.addRow("Winkel Hauptelement", self.b_haupt)
        f.addRow("Flap steiler als davor", self.b_flap)
        f.addRow("Slat zum Hauptelement", self.b_slat)
        f.addRow("Spalt (Slot Gap)", self.b_spalt)
        f.addRow("Overlap", self.b_overlap)
        self.flap_sehne = _zahl(10.0, 200.0, e.flap_sehne_max_prozent, 0, 5.0)
        self.flap_sehne.setSuffix(" %")
        self.flap_sehne.setToolTip("Flap-Sehne höchstens so viel Prozent des Hauptelements "
                                   "(V6, 23.11.2026: 100 %).")
        f.addRow("Flap-Sehne höchstens", self.flap_sehne)
        self.min_laenge = _zahl(0.0, 2000.0, e.min_laenge_mm, 0, 10.0)
        self.min_laenge.setSuffix(" mm")
        self.min_laenge.setToolTip("Der ganze Flügel muss mindestens so lang sein (V1, 23.11.2026). "
                                   "Zu kurze Entwürfe werden gestreckt. 0 = aus.")
        f.addRow("Mindestlänge", self.min_laenge)
        self.literatur = _ganz(0, 10, e.literatur_starts)
        self.literatur.setToolTip(
            "V13, 24.11.2026: So viele Startentwürfe bekommen die Lage der Flaps (Spalt, Overlap, "
            "Winkel) aus dem Motorsport mit Bodeneffekt (Southampton-Doppelflügel, F1-Studie "
            "Granados-Ortiz). Form und Sehnen bleiben zufällig. Höchstens ein Viertel der "
            "Population. 0 = aus.")
        f.addRow("Literatur-Startentwürfe", self.literatur)
        self.unruhe = QCheckBox("Unruhe in Klassen (periodisch nutzbar)")
        self.unruhe.setChecked(e.unruhe_klassen)
        self.unruhe.setToolTip("V4, 23.11.2026: Gleichmäßig schwingende Winkel zählen mit dem "
                               "Mittel über ganze Schwingungen. Schwellen vorläufig (Test B3/B4).")
        f.addRow("", self.unruhe)
        gz = QWidget(objectName="transparent")
        gzl = QHBoxLayout(gz)
        gzl.setContentsMargins(0, 0, 0, 0)
        self.gurney = QCheckBox("Gurney-Gen, bis")
        self.gurney.setChecked(e.gurney)
        self.gurney.setToolTip("V8, 23.11.2026: Leiste an der Hinterkante des letzten Elements. "
                               "Gebaut ab 0,3 % und 1 mm - darunter ist sie aus. Erst nach Test B8 "
                               "in einem großen Lauf einschalten.")
        self.gurney_max = _zahl(0.1, 5.0, e.gurney_max_prozent, 1, 0.5)
        self.gurney_max.setSuffix(" %")
        gzl.addWidget(self.gurney)
        gzl.addWidget(self.gurney_max)
        gzl.addStretch(1)
        f.addRow("Gurney-Flap", gz)
        self.kantenradien = QCheckBox("Kantenradien nach T 2.4.1")
        self.kantenradien.setChecked(e.kantenradien)
        self.kantenradien.setToolTip(
            "V12, 23.11.2026: Nase des Hauptelements mit mindestens 3 mm Radius (Prüfung), "
            "Hinterkante des letzten Elements mindestens 2 mm dick und rund, Gurney-Kante rund "
            "(1 mm). Verdeckte Kanten im Schlitz bleiben, wie sie sind.")
        f.addRow("", self.kantenradien)

        f.addRow(QLabel("RECHNUNG", objectName="abschnitt"))
        self.simwahl = QComboBox(objectName="schmal")
        self.simwahl.setMinimumWidth(0)
        f.addRow("Basis-Sim", self.simwahl)
        self.kerne = _ganz(1, 1024, 4)
        self.kerne.setToolTip("So viele Prozessorkerne darf der Lauf insgesamt nutzen. Das Tool "
                              "verteilt sie gleichmäßig auf die Rechnungen, die gleichzeitig laufen.")
        self.kerne.valueChanged.connect(self._aufwand)
        f.addRow("Kerne insgesamt", self.kerne)
        lz = QWidget(objectName="transparent")
        lzl = QHBoxLayout(lz)
        lzl.setContentsMargins(0, 0, 0, 0)
        self.lizenz_text = QLabel("", objectName="leise")
        lzl.addWidget(self.lizenz_text, 1)
        self.k_lizenzen = QPushButton("Lizenzen …")
        self.k_lizenzen.setCursor(Qt.PointingHandCursor)
        self.k_lizenzen.clicked.connect(self._lizenzen)
        lzl.addWidget(self.k_lizenzen)
        f.addRow("Lizenzen", lz)
        self.verteilung = QLabel("", objectName="leise")
        self.verteilung.setWordWrap(True)
        f.addRow("", self.verteilung)
        self.bewertung = QComboBox(objectName="schmal")
        self.bewertung.setMinimumWidth(0)
        self.bewertung.addItem("Star-CCM+", "starccm")
        self.bewertung.addItem("Panelverfahren (nur Test, ohne Lizenz)", "panel")
        f.addRow("Bewertung", self.bewertung)
        rollen.setWidget(innen)
        l.addWidget(rollen, 1)

        self.knopf_anlegen = QPushButton("Anlegen und Startgeneration erzeugen", objectName="primaer")
        self.knopf_anlegen.setCursor(Qt.PointingHandCursor)
        self.knopf_anlegen.clicked.connect(self.anlegen)
        l.addWidget(self.knopf_anlegen)
        self.hinweis_links = QLabel("", objectName="leise")
        self.hinweis_links.setWordWrap(True)
        l.addWidget(self.hinweis_links)
        self._aufwand()
        return w

    def _verteilung(self) -> tuple[int, int]:
        return dd_lauf.verteilung(self.kerne.value(), dd_lauf.lizenz_plaetze())

    def _aufwand(self, *_):
        n = self.population.value() + self.kinder.value() * self.generationen.value()
        if not hasattr(self, "verteilung"):
            return
        parallel, je = self._verteilung()
        # Erfahrung: 36 min mit 4 Kernen; weniger Kerne je Rechnung -> laenger (grob linear)
        minuten = MINUTEN_JE_KANDIDAT * max(1.0, 4 / je)
        h = n * minuten / 60.0 / parallel
        self.aufwand.setText(f"= {n} Rechnungen, etwa {h:.0f} h".replace(".", ","))
        plaetze = dd_lauf.lizenz_plaetze()
        anzahl = len(dd_lauf.lizenzen())
        self.lizenz_text.setText(f"{anzahl} Schlüssel, {plaetze} Plätze" if anzahl
                                 else "keiner eingetragen")
        self.verteilung.setText(f"→ {parallel} gleichzeitig, je {je} Kerne")
        mehr = (parallel < self.kerne.value() // dd_lauf.KERNE_MIN and parallel == max(plaetze, 1))
        self.verteilung.setToolTip(
            f"{parallel} Rechnung(en) laufen gleichzeitig, jede mit {je} Kernen. "
            + ("Mit mehr Lizenzplätzen könnten mehr gleichzeitig laufen." if mehr else
               f"Mindestens {dd_lauf.KERNE_MIN} Kerne je Rechnung."))

    def _lizenzen(self):
        if LizenzDialog(self).exec():
            self._aufwand()

    def _optimierung_zeigen(self, *_):
        pareto = (self.optimierung.currentData() or "pareto") == "pareto"
        self.ziel.setVisible(not pareto)
        self.ziel_text.setVisible(not pareto)
        self.untergrenze.setVisible(pareto)
        self.untergrenze_text.setVisible(pareto)

    def einstellungen(self) -> dd_lauf.Einstellungen:
        try:
            winkel = [float(w.replace(",", ".")) for w in re.split(r"[\s;]+", self.winkel.text().strip()) if w]
        except ValueError:
            winkel = []
        return dd_lauf.Einstellungen(
            name=self.name.text().strip(), ziel_cl=self.ziel.value(), winkel=winkel,
            optimierung=self.optimierung.currentData() or "pareto",
            pareto_untergrenze=self.untergrenze.value(),
            bodenabstand_mm=self.bodenabstand.value(), kantenradien=self.kantenradien.isChecked(),
            elemente=self.elemente.value(), slats=self.slats.value(),
            population=self.population.value(), kinder=self.kinder.value(),
            generationen=self.generationen.value(), seed=self.seed.value(),
            bewertung=self.bewertung.currentData(), winkel_relativ=self.relativ.isChecked(),
            haupt_winkel=self.b_haupt.wert(), flap_winkel=self.b_flap.wert(),
            slat_winkel=self.b_slat.wert(), spalt_mm=self.b_spalt.wert(),
            overlap_mm=self.b_overlap.wert(), sim=self.simwahl.currentData() or "",
            kerne=self._verteilung()[1], kerne_gesamt=self.kerne.value(),
            sweep_hoehe=self.hoehe_je_winkel.currentData() or "tiefster_punkt",
            flap_sehne_max_prozent=self.flap_sehne.value(), min_laenge_mm=self.min_laenge.value(),
            unruhe_klassen=self.unruhe.isChecked(), gurney=self.gurney.isChecked(),
            gurney_max_prozent=self.gurney_max.value(), literatur_starts=self.literatur.value())

    def _einstellungen_zeigen(self, e: dd_lauf.Einstellungen):
        self.name.setText(e.name)
        self.ziel.setValue(e.ziel_cl)
        i = self.optimierung.findData(e.optimierung)
        self.optimierung.setCurrentIndex(max(i, 0))
        self.untergrenze.setValue(e.pareto_untergrenze)
        self.bodenabstand.setValue(e.bodenabstand_mm)
        self.kantenradien.setChecked(e.kantenradien)
        self._optimierung_zeigen()
        self.winkel.setText(" ".join(f"{w:g}" for w in e.winkel))
        self.elemente.setValue(e.elemente)
        self.slats.setValue(e.slats)
        self.population.setValue(e.population)
        self.kinder.setValue(e.kinder)
        self.generationen.setValue(e.generationen)
        self.seed.setValue(e.seed)
        self.relativ.setChecked(e.winkel_relativ)
        self.b_haupt.setzen(e.haupt_winkel)
        self.b_flap.setzen(e.flap_winkel)
        self.b_slat.setzen(e.slat_winkel)
        self.b_spalt.setzen(e.spalt_mm)
        self.b_overlap.setzen(e.overlap_mm)
        i = self.hoehe_je_winkel.findData(e.sweep_hoehe)
        self.hoehe_je_winkel.setCurrentIndex(max(i, 0))
        self.flap_sehne.setValue(e.flap_sehne_max_prozent)
        self.min_laenge.setValue(e.min_laenge_mm)
        self.literatur.setValue(e.literatur_starts)
        self.unruhe.setChecked(e.unruhe_klassen)
        self.gurney.setChecked(e.gurney)
        self.gurney_max.setValue(e.gurney_max_prozent)
        self.kerne.setValue(e.kerne_gesamt)
        i = self.bewertung.findData(e.bewertung)
        self.bewertung.setCurrentIndex(max(i, 0))
        i = self.simwahl.findData(e.sim)
        if i >= 0:
            self.simwahl.setCurrentIndex(i)

    # -- Projekte -----------------------------------------------------------
    def _projekte_fuellen(self):
        self.simwahl.clear()
        sims = dd_lauf.sim_dateien(dd_lauf.testlauf_ordner())
        # 23.11.2026: Lauf v5 rechnete versehentlich mit Basis v1. Vorgewaehlt
        # ist jetzt die freigegebene Basis (00_Basis_freigegeben), gekennzeichnet.
        frei = -1
        for p in sims:
            freigegeben = p.parent.name == "00_Basis_freigegeben"
            self.simwahl.addItem(p.name + ("  (freigegeben)" if freigegeben else ""), str(p))
            if freigegeben and frei < 0:
                frei = self.simwahl.count() - 1
        if frei >= 0:
            self.simwahl.setCurrentIndex(frei)
        else:
            v3 = self.simwahl.findText("2D_Basis_Frontfluegel_v3.sim")
            if v3 >= 0:
                self.simwahl.setCurrentIndex(v3)
        if not sims:
            self.simwahl.addItem("wie in _pfade.bat", "")
        self.projektwahl.blockSignals(True)
        self.projektwahl.clear()
        self.projektwahl.addItem("Neues Projekt …", "")
        try:
            projekte = sorted((p for p in dd_lauf.PROJEKTE.iterdir()
                               if (p / "config.json").exists()),
                              key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            projekte = []
        for p in projekte:
            self.projektwahl.addItem(p.name, str(p))
        self.projektwahl.blockSignals(False)
        letztes = self.einst.value("lauf_projekt", "")
        i = self.projektwahl.findData(letztes)
        self.projektwahl.setCurrentIndex(i if i >= 0 else 0)
        self._projekt_gewaehlt()

    def _projekt_gewaehlt(self, *_):
        pfad = self.projektwahl.currentData()
        self.projekt = Path(pfad) if pfad else None
        self.sg, self.gewaehlt = None, 0
        self.name.setEnabled(self.projekt is None)
        if self.projekt:
            self.einst.setValue("lauf_projekt", str(self.projekt))
            e = dd_lauf.Einstellungen.laden(self.projekt)
            if e:
                self._einstellungen_zeigen(e)
            else:
                self.name.setText(self.projekt.name)
            try:
                self.sg = dd_lauf.Startgeneration(self.projekt)
                self._vorgabe_laden()
            except Exception as fehler:             # noqa: BLE001
                self.sg = None
                self.hinweis_links.setText(f"Projekt nicht lesbar: {fehler}")
        self.knopf_anlegen.setText("Startgeneration neu erzeugen" if self.projekt
                                   else "Anlegen und Startgeneration erzeugen")
        self._vorschau_zeichnen()
        self.aktualisieren()

    def _vorgabe_laden(self):
        import json
        import numpy as np
        datei = self.projekt / dd_lauf.STARTGENERATION
        if not datei.exists():
            return
        d = json.loads(datei.read_text(encoding="utf-8"))
        spalte = {n: i for i, n in enumerate(d["parameter"])}
        self.sg.entwuerfe = [dd_lauf.Entwurf(np.array([e["werte"][spalte[n]] for n in self.sg.namen]),
                                             e.get("herkunft", ""), e.get("hinweis", ""))
                             for e in d["entwuerfe"]]

    # -- Schritt 1 ------------------------------------------------------------
    def anlegen(self):
        if self._arbeiter is not None:
            return
        e = self.einstellungen()
        if self.projekt is not None and dd_lauf.laeufe(self.projekt):
            QMessageBox.information(self, "Projekt hat schon Läufe",
                                    "In diesem Projekt wurde schon gerechnet. Für neue "
                                    "Einstellungen bitte oben „Neues Projekt …“ wählen.")
            return
        if self.projekt is None and (dd_lauf.PROJEKTE / e.name).exists():
            QMessageBox.warning(self, "Name vergeben",
                                f"Ein Projekt „{e.name}“ gibt es schon. Bitte anderen Namen wählen.")
            return
        if self.projekt is not None:
            e.name = self.projekt.name
        try:
            self.projekt = dd_lauf.anlegen(e)
        except (ValueError, OSError) as fehler:
            QMessageBox.warning(self, "Einstellungen prüfen", str(fehler))
            return
        self.sg = dd_lauf.Startgeneration(self.projekt)
        self._ziehen(None)

    def _ziehen(self, plaetze):
        self.knopf_anlegen.setEnabled(False)
        self.fortschritt_vorschau.setVisible(True)
        self.fortschritt_vorschau.setValue(0)
        self.vorschau_text.setText("Entwürfe werden gezogen – nur baubare, das dauert etwas …")
        self._arbeiter = _Ziehen(self.sg, plaetze)
        self._arbeiter.fortschritt.connect(
            lambda k, n: (self.fortschritt_vorschau.setMaximum(n),
                          self.fortschritt_vorschau.setValue(k)))
        self._arbeiter.fertig.connect(self._gezogen)
        self._arbeiter.fehler.connect(self._ziehen_fehler)
        self._arbeiter.start()

    def _gezogen(self, ergebnis):
        if isinstance(ergebnis, dict):
            for p, entwurf in ergebnis.items():
                self.sg.entwuerfe[p] = entwurf
        else:
            self.sg.entwuerfe = ergebnis
            self.gewaehlt = 0
        self._fertig_ziehen()
        self.sg.speichern()
        self._projekt_merken()
        self._vorschau_zeichnen()
        self.aktualisieren()

    def _ziehen_fehler(self, text):
        self._fertig_ziehen()
        QMessageBox.warning(self, "Startgeneration", text)

    def _fertig_ziehen(self):
        if self._arbeiter is not None:
            self._arbeiter.wait(2000)
        self._arbeiter = None
        self.knopf_anlegen.setEnabled(True)
        self.fortschritt_vorschau.setVisible(False)

    def _projekt_merken(self):
        pfad = str(self.projekt)
        if self.projektwahl.findData(pfad) < 0:
            self.projektwahl.blockSignals(True)
            self.projektwahl.insertItem(1, self.projekt.name, pfad)
            self.projektwahl.setCurrentIndex(1)
            self.projektwahl.blockSignals(False)
            self.einst.setValue("lauf_projekt", pfad)
            self.name.setEnabled(False)
            self.knopf_anlegen.setText("Startgeneration neu erzeugen")

    # -- Mitte: Vorschau ---------------------------------------------------------
    def _vorschau_bauen(self, l):
        import matplotlib
        matplotlib.use("QtAgg")
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(8, 6), dpi=100)
        self.leinwand = FigureCanvasQTAgg(self.fig)
        self.leinwand.setStyleSheet("background: transparent;")
        # Vorschau nimmt nur den Platz, der neben Einstellungen und Lauf uebrig bleibt
        # (sonst drueckt ihre Wunschbreite von 800 px die Einstellungen zusammen)
        from PySide6.QtWidgets import QSizePolicy
        self.leinwand.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.leinwand.setMinimumSize(200, 160)
        self.leinwand.mpl_connect("button_press_event", self._klick)
        l.addWidget(self.leinwand, 1)
        self.fortschritt_vorschau = QProgressBar()
        self.fortschritt_vorschau.setVisible(False)
        l.addWidget(self.fortschritt_vorschau)
        self.vorschau_text = QLabel("", objectName="gedaempft")
        self.vorschau_text.setWordWrap(True)
        self.vorschau_text.setMinimumHeight(58)
        self.vorschau_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        l.addWidget(self.vorschau_text)
        # Knoepfe brechen bei wenig Breite in die naechste Zeile um (kleine Bildschirme)
        from .anpassung import FlussLayout
        knopf_feld = QWidget(objectName="transparent")
        knoepfe = FlussLayout(knopf_feld, abstand=8, zeilenabstand=6)
        self.k_neu = QPushButton("Neu würfeln")
        self.k_start = QPushButton("Startentwurf einsetzen")
        self.k_bekannt = QPushButton("Gerechneten Flügel einsetzen …")
        self.k_alle = QPushButton("Alle außer Platz 1 neu")
        for k in (self.k_neu, self.k_start, self.k_bekannt, self.k_alle):
            k.setCursor(Qt.PointingHandCursor)
            knoepfe.addWidget(k)
        self.k_neu.clicked.connect(lambda: self._ersetzen("neu"))
        self.k_start.clicked.connect(lambda: self._ersetzen("start"))
        self.k_bekannt.clicked.connect(lambda: self._ersetzen("bekannt"))
        self.k_alle.clicked.connect(lambda: self._ersetzen("alle"))
        l.addWidget(knopf_feld)

    def _vorschau_zeichnen(self):
        F = self._farben()
        self.fig.clear()
        self.fig.patch.set_facecolor(F.flaeche)
        self._zellen = []
        entwuerfe = self.sg.entwuerfe if self.sg else []
        for k in (self.k_neu, self.k_start, self.k_bekannt, self.k_alle):
            k.setEnabled(bool(entwuerfe) and self._arbeiter is None and not self._hat_lauf())
        if not entwuerfe:
            self.vorschau_text.setText("Links einstellen und „Anlegen und Startgeneration erzeugen“ "
                                       "drücken. Dann erscheinen hier alle Entwürfe der ersten "
                                       "Generation, bevor irgendetwas gerechnet wird.")
            self.leinwand.draw_idle()
            self._lauf_knoepfe()
            return
        n = len(entwuerfe)
        spalten = 2 if n <= 4 else (3 if n <= 9 else 4)
        zeilen = -(-n // spalten)
        farben = [F.marke, F.akzent, F.gut, "#c792ea", "#ffcb6b"]
        # alle im selben Massstab, damit man Groessen vergleichen kann
        geometrien = []
        for e in entwuerfe:
            try:
                geometrien.append(self.sg.geometrie(e))
            except Exception:                      # noqa: BLE001
                geometrien.append(([], 1.0, []))
        breite, hoehe = 100.0, 40.0
        for platziert, _v, _g in geometrien:
            if platziert:
                import numpy as np
                pkt = np.vstack([p.contour for p in platziert])
                breite = max(breite, float(np.ptp(pkt[:, 0])))
                hoehe = max(hoehe, float(np.ptp(pkt[:, 1])))
        breite, hoehe = breite * 1.08, hoehe * 1.15
        for i, e in enumerate(entwuerfe):
            ax = self.fig.add_subplot(zeilen, spalten, i + 1)
            ax.set_facecolor(F.karte if i == self.gewaehlt else F.flaeche)
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_color(F.akzent if i == self.gewaehlt else F.linie)
                s.set_linewidth(2.0 if i == self.gewaehlt else 0.8)
            platziert, v, _g = geometrien[i]
            for j, p in enumerate(platziert):
                ax.fill(p.contour[:, 0], p.contour[:, 1], color=farben[j % len(farben)],
                        alpha=0.85, linewidth=0)
            if platziert:
                import numpy as np
                pkt = np.vstack([p.contour for p in platziert])
                mx, my = float(pkt[:, 0].mean()), float(pkt[:, 1].mean())
                mx = (float(pkt[:, 0].min()) + float(pkt[:, 0].max())) / 2
                my = (float(pkt[:, 1].min()) + float(pkt[:, 1].max())) / 2
                ax.set_xlim(mx - breite / 2, mx + breite / 2)
                ax.set_ylim(my - hoehe / 2, my + hoehe / 2)
            ax.set_aspect("equal", adjustable="box")
            titel = f"{i + 1}  ·  {e.herkunft}"
            if v > 0:
                titel += "  ·  nicht baubar"
            ax.set_title(titel, fontsize=8.5, color=F.schlecht if v > 0 else F.text_2,
                         loc="left", pad=3)
            self._zellen.append((ax, i))
        self.fig.subplots_adjust(left=0.01, right=0.99, top=0.95, bottom=0.02,
                                 wspace=0.05, hspace=0.32)
        self.leinwand.draw_idle()
        self._auswahl_text()
        self._lauf_knoepfe()

    def _klick(self, ereignis):
        for ax, i in self._zellen:
            if ereignis.inaxes is ax:
                self.gewaehlt = i
                self._vorschau_zeichnen()
                return

    def _auswahl_text(self):
        if not self.sg or not self.sg.entwuerfe:
            return
        e = self.sg.entwuerfe[self.gewaehlt]
        kz = self.sg.kennzahlen(e)
        m = kz["main"]
        teile = []
        for j, name in enumerate(kz["namen"]):
            t = f"<b>{name}</b> {kz['sehnen'][j]:.0f} mm, {kz['winkel'][j]:+.1f}°"
            if j != m:
                t += f", Spalt {kz['spalt'][j]:.1f}, Overlap {kz['overlap'][j]:.1f} mm"
            teile.append(t)
        text = f"Platz {self.gewaehlt + 1} ({e.herkunft}):  " + "  ·  ".join(teile)
        if e.hinweis:
            text += f"<br><i>{e.hinweis}</i>"
        _p, v, gruende = self.sg.geometrie(e)
        if v > 0:
            text += "<br>Nicht baubar: " + "; ".join(gruende[:3])
        self.vorschau_text.setText(text.replace(".", ","))

    def _ersetzen(self, art):
        if not self.sg or not self.sg.entwuerfe or self._arbeiter is not None:
            return
        if art == "neu":
            self._ziehen([self.gewaehlt])
            return
        if art == "alle":
            self._ziehen(list(range(1, len(self.sg.entwuerfe))))
            return
        if art == "start":
            self.sg.entwuerfe[self.gewaehlt] = self.sg.startentwurf()
        else:
            start = self.einst.value("lauf_bekannt_ordner", str(Path.home()))
            o = QFileDialog.getExistingDirectory(
                self, "Gerechneten Flügel wählen (Ordner mit erbgut.json, z. B. "
                      "OPT_G003_CHILD_0001 oder kandidat_03)", start)
            if not o:
                return
            self.einst.setValue("lauf_bekannt_ordner", str(Path(o).parent))
            try:
                self.sg.entwuerfe[self.gewaehlt] = self.sg.bekannt(Path(o))
            except (ValueError, OSError, KeyError) as fehler:
                QMessageBox.warning(self, "Flügel passt nicht", str(fehler))
                return
        self.sg.speichern()
        self._vorschau_zeichnen()

    # -- rechts: Lauf ---------------------------------------------------------------
    def _lauf_panel(self):
        w, l = _panel()
        w.setMinimumWidth(260)
        w.setMaximumWidth(360)
        l.addWidget(QLabel("2  ·  LAUF", objectName="abschnitt"))
        self.k_starten = QPushButton("Lauf starten", objectName="primaer")
        self.k_starten.setCursor(Qt.PointingHandCursor)
        self.k_starten.clicked.connect(self.starten)
        l.addWidget(self.k_starten)
        self.lauf_text = QLabel("", objectName="gedaempft")
        self.lauf_text.setWordWrap(True)
        l.addWidget(self.lauf_text)
        self.lauf_balken = QProgressBar()
        l.addWidget(self.lauf_balken)
        self.protokoll = QPlainTextEdit()
        self.protokoll.setReadOnly(True)
        self.protokoll.setLineWrapMode(QPlainTextEdit.NoWrap)
        l.addWidget(self.protokoll, 1)
        zeile = QHBoxLayout()
        self.k_ansehen = QPushButton("Ergebnisse ansehen")
        self.k_abbrechen = QPushButton("Abbrechen")
        for k in (self.k_ansehen, self.k_abbrechen):
            k.setCursor(Qt.PointingHandCursor)
            zeile.addWidget(k)
        self.k_ansehen.clicked.connect(self._ansehen)
        self.k_abbrechen.clicked.connect(self.abbrechen)
        l.addLayout(zeile)
        hinweis = QLabel("Der Lauf läuft in einem eigenen, minimierten Fenster. Das AeroTool "
                         "darf dabei geschlossen werden. Den Rechner nicht ausschalten.",
                         objectName="leise")
        hinweis.setWordWrap(True)
        l.addWidget(hinweis)
        return w

    def _hat_lauf(self) -> bool:
        return bool(self.projekt and dd_lauf.laeufe(self.projekt))

    def _lauf_knoepfe(self):
        bereit = bool(self.sg and self.sg.entwuerfe and self._arbeiter is None)
        self.k_starten.setEnabled(bereit and not self._hat_lauf())
        self.k_ansehen.setEnabled(self._hat_lauf())

    def starten(self):
        if not self.projekt or not self.sg or not self.sg.entwuerfe:
            return
        e = self.einstellungen()
        if e.bewertung == "starccm" and not dd_lauf.lizenz_vorhanden():
            QMessageBox.warning(
                self, "Lizenz fehlt",
                "Auf diesem Rechner ist noch kein Lizenzschlüssel gespeichert.\n\n"
                "Links unter RECHNUNG auf „Lizenzen …“ klicken und ihn eintragen.")
            return
        n = len(self.sg.entwuerfe)
        gesamt = e.bewertungen
        parallel, je = self._verteilung() if e.bewertung == "starccm" else (1, e.kerne)
        antwort = QMessageBox.question(
            self, "Lauf starten",
            f"Projekt {self.projekt.name}\n{n} Entwürfe in der ersten Generation, "
            f"{gesamt} Rechnungen insgesamt ({self.aufwand.text().lstrip('= ')}).\n"
            f"Basis-Sim: {Path(e.sim).name if e.sim else 'wie in _pfade.bat'}\n"
            f"{parallel} Rechnung(en) gleichzeitig mit je {je} Kernen "
            f"({e.kerne_gesamt} Kerne insgesamt).\n\nJetzt starten?")
        if antwort != QMessageBox.Yes:
            return
        self.sg.speichern()
        e.name = self.projekt.name
        e.speichern(self.projekt)
        try:
            dd_lauf.starten(self.projekt, sim=e.sim, kerne=je, parallel=parallel)
        except (RuntimeError, OSError) as fehler:
            QMessageBox.warning(self, "Starten nicht möglich", str(fehler))
            return
        self.k_starten.setEnabled(False)
        self.lauf_text.setText("Gestartet – die ersten Zeilen erscheinen in ein paar Sekunden.")
        self.uhr.start()
        QTimer.singleShot(4000, self.aktualisieren)

    def abbrechen(self):
        if not self.projekt:
            return
        if QMessageBox.question(self, "Lauf abbrechen",
                                f"Lauf {self.projekt.name} wirklich abbrechen? Star-CCM+ wird "
                                "dabei beendet, der laufende Kandidat ist verloren.") != QMessageBox.Yes:
            return
        text = dd_lauf.stoppen(self.projekt.name)
        self.lauf_text.setText("Abgebrochen. " + (text[:200] if text else ""))
        self.aktualisieren()

    def _ansehen(self):
        alle = dd_lauf.laeufe(self.projekt) if self.projekt else []
        if alle:
            self.ergebnisse_ansehen.emit(alle[-1])

    def aktualisieren(self):
        self._aufwand()                     # Lizenzen koennen sich geaendert haben
        if not self.projekt:
            self.lauf_text.setText("Noch kein Projekt.")
            self.lauf_balken.setValue(0)
            self.protokoll.setPlainText("")
            self.k_abbrechen.setEnabled(False)
            self._lauf_knoepfe()
            return
        try:
            s = dd_lauf.status(self.projekt)
        except Exception as fehler:          # noqa: BLE001 - die Anzeige darf nie stehen bleiben
            self.lauf_text.setText(f"Status nicht lesbar: {fehler}")
            return
        try:
            laeuft = dd_lauf.laeuft(self.projekt.name)
        except Exception:                    # noqa: BLE001
            laeuft = None
        text = s.text
        if s.lauf is not None and not s.beendet and laeuft is False:
            text += "  ·  Fenster ist zu (abgebrochen?)"
        self.lauf_text.setText(text)
        self.lauf_balken.setMaximum(max(s.gesamt, 1))
        self.lauf_balken.setValue(s.fertig)
        self.protokoll.setPlainText("\n".join(s.zeilen))
        self.protokoll.verticalScrollBar().setValue(self.protokoll.verticalScrollBar().maximum())
        self.k_abbrechen.setEnabled(bool(s.lauf) and not s.beendet and laeuft is not False)
        if s.lauf is not None and not s.beendet:
            self.uhr.start()
        else:
            self.uhr.stop()
        self._lauf_knoepfe()

    def thema(self):
        self._vorschau_zeichnen()
