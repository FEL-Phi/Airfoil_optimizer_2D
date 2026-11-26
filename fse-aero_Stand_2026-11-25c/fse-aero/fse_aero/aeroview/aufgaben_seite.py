"""Reiter "Tests": Tests und Studien aus dem AeroTool starten (Wunsch Marco 25.11.2026).

Links die Aufgaben (Test aus dem Testplan, Netzstudie, Mehrfachbewertung,
Unruhe nachrechnen, Stufe 2, HPC einrichten), in der Mitte Erklaerung und
Einstellungen, rechts die letzten Auftraege mit Protokoll, Anhalten und
Ergebnisordner. Die Logik steht in fse_aero/aufgaben.py (ohne Qt).
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from .. import aufgaben as A
from .. import dd_lauf
from .lauf_seite import LizenzDialog, _ganz, _panel

ZEICHEN = {"laeuft": "●", "wartet": "◌", "fertig": "✓", "fehler": "✕", "angehalten": "■",
           "abgebrochen": "✕"}
WORTE = {"laeuft": "läuft", "wartet": "startet …", "fertig": "fertig", "fehler": "Fehler",
         "angehalten": "angehalten", "abgebrochen": "abgebrochen"}
MINUTEN_JE_RECHNUNG = 35        # Erfahrung v4/v5 auf WS0X, 4 Kerne (grob)
# Listen im Stil des AeroTools (Akzent orange wie der Start-Knopf, passt zu Dark und Light)
LISTENSTIL = """
QListWidget#aufgabenliste { background: transparent; border: none; outline: none; }
QListWidget#aufgabenliste::item { padding: 6px 8px; border-radius: 8px; margin: 1px 0px; }
QListWidget#aufgabenliste::item:selected { background: rgba(242, 153, 74, 0.24); color: palette(window-text); }
QListWidget#aufgabenliste::item:hover:!selected { background: rgba(128, 128, 128, 0.14); }
"""


class AufgabenSeite(QWidget):
    def __init__(self, farben: Callable, einst, aktueller_lauf: Callable[[], Path | None] = lambda: None):
        super().__init__()
        self._farben, self.einst, self._aktueller_lauf = farben, einst, aktueller_lauf
        self.testlauf = dd_lauf.testlauf_ordner()
        self._laeufe: list[A.Lauf] = []
        self._felder: dict[str, tuple[A.Feld, QWidget, QLabel]] = {}
        self._aufgabe: A.Aufgabe | None = None
        aussen = QHBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(14)
        aussen.addWidget(self._liste_bauen(), 0)
        aussen.addWidget(self._mitte_bauen(), 1)
        aussen.addWidget(self._auftraege_bauen(), 1)
        self.uhr = QTimer(self)
        self.uhr.setInterval(2000)
        self.uhr.timeout.connect(self._auftraege_auffrischen)
        self._laeufe_laden()
        self._erste_waehlen()
        self._auftraege_auffrischen()

    # -- links: Aufgaben ----------------------------------------------------
    def _liste_bauen(self):
        w, l = _panel()
        w.setMinimumWidth(220)
        w.setMaximumWidth(300)
        l.addWidget(QLabel("1  ·  AUFGABE", objectName="abschnitt"))
        self.liste = QListWidget(objectName="aufgabenliste")
        self.liste.setStyleSheet(LISTENSTIL)
        self.liste.setFocusPolicy(Qt.NoFocus)
        self.liste.setWordWrap(True)
        gruppe = None
        for a in A.aufgaben():
            if a.gruppe != gruppe:
                gruppe = a.gruppe
                kopf = QListWidgetItem(gruppe.upper())
                kopf.setFlags(Qt.NoItemFlags)
                f = QFont()
                f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
                f.setBold(True)
                f.setLetterSpacing(QFont.PercentageSpacing, 110)
                kopf.setFont(f)
                kopf.setForeground(QColor(140, 140, 140))
                kopf.setSizeHint(QSize(0, 34 if self.liste.count() else 26))
                self.liste.addItem(kopf)
            it = QListWidgetItem(a.titel)
            it.setData(Qt.UserRole, a.schluessel)
            self.liste.addItem(it)
        self.liste.currentItemChanged.connect(self._aufgabe_gewaehlt)
        l.addWidget(self.liste, 1)
        hinweis = QLabel("Statistik und Ergebnistabelle haben eigene Reiter. Einen ganzen "
                         "Optimierungslauf startet der Reiter „Neuer Lauf“.", objectName="leise")
        hinweis.setWordWrap(True)
        l.addWidget(hinweis)
        return w

    def _erste_waehlen(self):
        for i in range(self.liste.count()):
            if self.liste.item(i).data(Qt.UserRole):
                self.liste.setCurrentRow(i)
                return

    # -- Mitte: Erklaerung + Einstellungen ------------------------------------
    def _mitte_bauen(self):
        w, l = _panel()
        w.setMinimumWidth(320)
        l.addWidget(QLabel("2  ·  EINSTELLUNGEN", objectName="abschnitt"))
        rollen = QScrollArea()
        rollen.setWidgetResizable(True)
        rollen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        innen = QWidget(objectName="transparent")
        il = QVBoxLayout(innen)
        il.setContentsMargins(0, 0, 6, 0)
        il.setSpacing(8)
        # Titel und Erklaerung rollen mit (kleine Bildschirme: sonst abgeschnitten)
        self.titel = QLabel("", objectName="titel")
        self.titel.setWordWrap(True)
        il.addWidget(self.titel)
        self.text = QLabel("", objectName="gedaempft")
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        il.addWidget(self.text)
        self.formular_feld = QWidget(objectName="transparent")
        il.addWidget(self.formular_feld)
        il.addStretch(1)
        self.formular = QFormLayout(self.formular_feld)
        self.formular.setContentsMargins(0, 4, 0, 0)
        self.formular.setVerticalSpacing(8)
        self.formular.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.formular.setLabelAlignment(Qt.AlignLeft)
        rollen.setWidget(innen)
        l.addWidget(rollen, 1)
        # Basis-Sim und Kerne (nur fuer Rechnungen mit Star-CCM+)
        self.star_feld = QWidget(objectName="transparent")
        sf = QFormLayout(self.star_feld)
        sf.setContentsMargins(0, 0, 6, 0)
        sf.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.simwahl = QComboBox(objectName="schmal")
        self.simwahl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.simwahl.setMinimumContentsLength(10)
        self.simwahl.addItem("wie in _pfade.bat (freigegebene Basis)", "")
        for p in dd_lauf.sim_dateien(self.testlauf):
            self.simwahl.addItem(p.name, str(p))
        self.simwahl.setToolTip("Mit welcher Basis-Sim gerechnet wird (wie im Reiter „Neuer Lauf“).")
        sf.addRow("Basis-Sim", self.simwahl)
        self.kerne = _ganz(1, 256, int(self.einst.value("aufgabe_kerne", 4)))
        self.kerne.setToolTip("Kerne je Rechnung. Auf dem HPC gilt die Einstellung aus HPC einrichten.")
        sf.addRow("Kerne je Rechnung", self.kerne)
        l.addWidget(self.star_feld)
        self.schaetzung = QLabel("", objectName="leise")
        self.schaetzung.setWordWrap(True)
        l.addWidget(self.schaetzung)
        self.k_start = QPushButton("Starten", objectName="primaer")
        self.k_start.setCursor(Qt.PointingHandCursor)
        self.k_start.clicked.connect(self.starten)
        l.addWidget(self.k_start)
        return w

    def _laeufe_laden(self):
        try:
            self._laeufe = A.laeufe_finden(self.testlauf)
        except Exception:                        # noqa: BLE001
            self._laeufe = []

    def _aufgabe_gewaehlt(self, item, _vorher=None):
        if item is None or not item.data(Qt.UserRole):
            return
        a = A.aufgabe(item.data(Qt.UserRole))
        self._aufgabe = a
        self.titel.setText(a.titel)
        self.text.setText(a.text)
        while self.formular.rowCount():
            self.formular.removeRow(0)
        self._felder = {}
        for f in a.felder:
            feld = self._feld_bauen(f)
            beschriftung = QLabel(f.titel)
            beschriftung.setWordWrap(True)
            if f.hilfe:
                feld.setToolTip(f.hilfe)
                beschriftung.setToolTip(f.hilfe)
            self.formular.addRow(beschriftung, feld)
            self._felder[f.name] = (f, feld, beschriftung)
        if not a.felder:
            self.formular.addRow(QLabel("Keine Einstellungen – das Fenster fragt selbst.", objectName="leise"))
        self.k_start.setText("Fenster öffnen" if a.interaktiv else "Starten")
        self._aktualisieren()

    def _feld_bauen(self, f: A.Feld) -> QWidget:
        if f.art == "lauf":
            box = QComboBox(objectName="schmal")    # Thema: sonst mind. 240 px breit
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(10)        # kleine Bildschirme: Text wird gekuerzt
            aktuell = self._aktueller_lauf()
            wahl = 0
            for i, lauf in enumerate(self._laeufe):
                box.addItem(lauf.anzeige, i)
                if aktuell is not None and Path(aktuell).resolve() in (lauf.lauf.resolve(),):
                    wahl = i
            if not self._laeufe:
                box.addItem("– kein Lauf gefunden –", -1)
            box.setCurrentIndex(wahl)
            box.currentIndexChanged.connect(lambda _i: self._aktualisieren())
            neu = QPushButton("↻")
            neu.setToolTip("Läufe neu suchen")
            neu.setFixedWidth(36)
            neu.clicked.connect(self._laeufe_neu)
            zeile = QWidget(objectName="transparent")
            hl = QHBoxLayout(zeile)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(box, 1)
            hl.addWidget(neu)
            zeile.box = box
            return zeile
        if f.art == "auswahl":
            box = QComboBox(objectName="schmal")
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(10)
            for wert, text in f.auswahl:
                box.addItem(text, wert)
            i = box.findData(f.vorgabe)
            box.setCurrentIndex(max(0, i))
            box.currentIndexChanged.connect(lambda _i: self._aktualisieren())
            return box
        if f.art == "zahl":
            s = QSpinBox()
            s.setRange(f.minimum, f.maximum)
            s.setValue(int(f.vorgabe or 0))
            s.setFixedWidth(84)
            s.valueChanged.connect(lambda _v: self._aktualisieren())
            return s
        if f.art == "schalter":
            c = QCheckBox()
            c.setChecked(bool(f.vorgabe))
            c.toggled.connect(lambda _v: self._aktualisieren())
            return c
        if f.art in ("ordner", "datei"):
            zeile = QWidget(objectName="transparent")
            hl = QHBoxLayout(zeile)
            hl.setContentsMargins(0, 0, 0, 0)
            e = QLineEdit(str(f.vorgabe or ""))
            e.textChanged.connect(lambda _t: self._aktualisieren())
            k = QPushButton("…")
            k.setFixedWidth(36)

            def waehlen(_=False, e=e, art=f.art):
                if art == "ordner":
                    p = QFileDialog.getExistingDirectory(self, "Ordner wählen", e.text() or str(Path.home()))
                else:
                    p, _f = QFileDialog.getOpenFileName(self, "Datei wählen", e.text() or str(Path.home()),
                                                        "Star-CCM+ (*.sim);;Alle Dateien (*)")
                if p:
                    e.setText(p)
            k.clicked.connect(waehlen)
            hl.addWidget(e, 1)
            hl.addWidget(k)
            zeile.edit = e
            return zeile
        e = QLineEdit(str(f.vorgabe or ""))
        e.textChanged.connect(lambda _t: self._aktualisieren())
        return e

    def _laeufe_neu(self):
        self._laeufe_laden()
        if self.liste.currentItem() is not None:
            self._aufgabe_gewaehlt(self.liste.currentItem())

    def werte(self) -> dict:
        w = {}
        for name, (f, feld, _b) in self._felder.items():
            if f.art == "lauf":
                i = feld.box.currentData()
                w[name] = self._laeufe[i] if isinstance(i, int) and 0 <= i < len(self._laeufe) else None
            elif f.art == "auswahl":
                w[name] = feld.currentData()
            elif f.art == "zahl":
                w[name] = feld.value()
            elif f.art == "schalter":
                w[name] = feld.isChecked()
            elif f.art in ("ordner", "datei"):
                w[name] = feld.edit.text().strip()
            else:
                w[name] = feld.text().strip()
        if self.testlauf is not None:
            w["basis_ordner"] = str(Path(self.testlauf).parent.parent)
        return w

    def _aktualisieren(self):
        a = self._aufgabe
        if a is None:
            return
        w = self.werte()
        for f, feld, beschriftung in self._felder.values():
            zeigen = f.sichtbar is None or bool(f.sichtbar(w))
            feld.setVisible(zeigen)
            beschriftung.setVisible(zeigen)
        echt = a.star and not a.interaktiv and w.get("bewertung") != "panel"
        self.star_feld.setVisible(echt)
        teile = []
        try:
            n = a.rechnungen(w)
        except Exception:                        # noqa: BLE001
            n = None
        if n:
            parallel = max(1, int(w.get("parallel") or 1))
            teile.append(f"= {n} Rechnung{'en' if n != 1 else ''}")
            if echt:
                stunden = n * MINUTEN_JE_RECHNUNG / parallel / 60
                teile.append(f"lokal grob {stunden:.1f} h" if stunden >= 1 else
                             f"lokal grob {stunden * 60:.0f} min")
        try:
            ziel = a.ergebnis(w)
        except Exception:                        # noqa: BLE001
            ziel = None
        if ziel:
            teile.append(f"Ergebnis: {ziel}")
        fehlt = A.fehlt(a, w) if not a.interaktiv else []
        if fehlt:
            teile.append("Fehlt: " + " ".join(fehlt))
        self.schaetzung.setText("  ·  ".join(teile))
        self.k_start.setEnabled(not fehlt)

    # -- Starten ------------------------------------------------------------
    def starten(self):
        a = self._aufgabe
        if a is None:
            return
        w = self.werte()
        echt = a.star and not a.interaktiv and w.get("bewertung") != "panel"
        if echt and not dd_lauf.lizenz_vorhanden():
            antwort = QMessageBox.question(
                self, "Lizenz fehlt",
                "Für Star-CCM+ ohne Fenster braucht das Werkzeug einen Power-on-Demand-Schlüssel. "
                "Jetzt eintragen? (Er wird nur auf diesem Rechner gespeichert.)")
            if antwort != QMessageBox.Yes or not LizenzDialog(self).exec():
                return
        self.einst.setValue("aufgabe_kerne", self.kerne.value())
        try:
            auftrag = A.starten(a, w, testlauf=self.testlauf, sim=self.simwahl.currentData() or "",
                                kerne=self.kerne.value() if echt else 0)
        except Exception as fehler:              # noqa: BLE001
            QMessageBox.warning(self, "Starten ging nicht", str(fehler))
            return
        self._auftraege_auffrischen(waehlen=auftrag)

    # -- rechts: Auftraege ----------------------------------------------------
    def _auftraege_bauen(self):
        w, l = _panel()
        w.setMinimumWidth(300)
        l.addWidget(QLabel("3  ·  AUFTRÄGE", objectName="abschnitt"))
        self.auftragsliste = QListWidget(objectName="aufgabenliste")
        self.auftragsliste.setStyleSheet(LISTENSTIL)
        self.auftragsliste.setFocusPolicy(Qt.NoFocus)
        self.auftragsliste.setMaximumHeight(200)
        self.auftragsliste.setWordWrap(True)
        self.auftragsliste.currentItemChanged.connect(lambda _a, _b: self._protokoll_zeigen())
        l.addWidget(self.auftragsliste)
        self.auftrag_text = QLabel("", objectName="gedaempft")
        self.auftrag_text.setWordWrap(True)
        self.auftrag_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        l.addWidget(self.auftrag_text)
        self.protokoll = QPlainTextEdit()
        self.protokoll.setReadOnly(True)
        self.protokoll.setLineWrapMode(QPlainTextEdit.NoWrap)
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        self.protokoll.setFont(f)
        self.protokoll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        l.addWidget(self.protokoll, 1)
        from .anpassung import FlussLayout
        knopf_feld = QWidget(objectName="transparent")
        knoepfe = FlussLayout(knopf_feld, abstand=8, zeilenabstand=6)   # bricht bei wenig Breite um
        self.k_anhalten = QPushButton("Anhalten")
        self.k_anhalten.clicked.connect(self._anhalten)
        self.k_ergebnis = QPushButton("Ergebnis öffnen")
        self.k_ergebnis.clicked.connect(self._ergebnis_oeffnen)
        self.k_ordner = QPushButton("Protokoll-Ordner")
        self.k_ordner.clicked.connect(self._ordner_oeffnen)
        for k in (self.k_anhalten, self.k_ergebnis, self.k_ordner):
            k.setCursor(Qt.PointingHandCursor)
            knoepfe.addWidget(k)
        l.addWidget(knopf_feld)
        return w

    def _gewaehlter_auftrag(self) -> A.Auftrag | None:
        it = self.auftragsliste.currentItem()
        return A.Auftrag(Path(it.data(Qt.UserRole))) if it is not None else None

    def _auftraege_auffrischen(self, waehlen: A.Auftrag | None = None):
        vorher = self._gewaehlter_auftrag()
        ziel = str((waehlen or vorher).ordner) if (waehlen or vorher) else None
        self.auftragsliste.blockSignals(True)
        self.auftragsliste.clear()
        neu_wahl = 0
        for i, au in enumerate(A.auftraege()):
            st = au.status()
            dauer = au.dauer_text()
            # zwei Zeilen: passt auch auf kleine Bildschirme
            it = QListWidgetItem(f"{ZEICHEN.get(st, '·')}  {au.titel}\n     {WORTE.get(st, st)}"
                                 + (f"  ·  {dauer}" if dauer else ""))
            it.setData(Qt.UserRole, str(au.ordner))
            it.setToolTip(au.ordner.name)
            self.auftragsliste.addItem(it)
            if ziel and str(au.ordner) == ziel:
                neu_wahl = i
        self.auftragsliste.blockSignals(False)
        if self.auftragsliste.count():
            self.auftragsliste.setCurrentRow(neu_wahl)
        self._protokoll_zeigen()

    def _protokoll_zeigen(self):
        au = self._gewaehlter_auftrag()
        if au is None:
            self.auftrag_text.setText("Noch keine Aufträge. Links eine Aufgabe wählen und starten.")
            self.protokoll.setPlainText("")
            for k in (self.k_anhalten, self.k_ergebnis, self.k_ordner):
                k.setEnabled(False)
            return
        st = au.status()
        d = au.daten
        text = f"{au.titel}  ·  {WORTE.get(st, st)}"
        if st == "wartet":
            text += " – die Startdatei bereitet Star-CCM+ und die Lizenz vor."
        elif st == "fehler" and not au.zustand:
            text += " – die Startdatei kam nicht bis zum Start (Meldung unten)."
        elif st == "abgebrochen":
            text += " – das Programm lief nicht mehr (Rechner neu gestartet oder beendet?)."
        if d.get("ergebnis"):
            text += f"\nErgebnis: {d['ergebnis']}"
        self.auftrag_text.setText(text)
        alt = self.protokoll.toPlainText()
        neu = au.protokoll()
        if neu != alt:
            unten = self.protokoll.verticalScrollBar().value() >= self.protokoll.verticalScrollBar().maximum() - 4
            self.protokoll.setPlainText(neu)
            if unten:
                self.protokoll.verticalScrollBar().setValue(self.protokoll.verticalScrollBar().maximum())
        self.k_anhalten.setEnabled(st in ("laeuft", "wartet"))
        self.k_ergebnis.setEnabled(bool(d.get("ergebnis")) and Path(d.get("ergebnis", "")).exists())
        self.k_ordner.setEnabled(True)

    def _anhalten(self):
        au = self._gewaehlter_auftrag()
        if au is None:
            return
        if QMessageBox.question(self, "Anhalten", f"„{au.titel}“ wirklich anhalten? Laufende "
                                "Star-CCM+-Rechnungen dieses Auftrags werden beendet. Fertige "
                                "Rechnungen bleiben; neu starten setzt dort fort.") != QMessageBox.Yes:
            return
        A.anhalten(au)
        self._auftraege_auffrischen()

    def _ergebnis_oeffnen(self):
        au = self._gewaehlter_auftrag()
        if au is not None and au.daten.get("ergebnis"):
            A.oeffnen(Path(au.daten["ergebnis"]))

    def _ordner_oeffnen(self):
        au = self._gewaehlter_auftrag()
        if au is not None:
            A.oeffnen(au.ordner)

    # Protokoll nur auffrischen, solange der Reiter zu sehen ist
    def showEvent(self, ev):
        super().showEvent(ev)
        self.uhr.start()
        self._auftraege_auffrischen()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.uhr.stop()
