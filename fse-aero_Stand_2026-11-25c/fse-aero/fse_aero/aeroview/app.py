"""
Aero-Tool (Aerodynamics Viewer) - alles zu den 2D-Studien in einem Fenster
(Deefholt Dynamics). Reiter: Varianten, Verlauf, Statistik, Laeufe vergleichen,
Ergebnistabelle (mit Knopf "Excel erstellen"), Neuer Lauf. Statistik, Vergleich
und Tabelle: fse_aero/aeroview/auswertung.py (rechnen im Hintergrund).

    python -m fse_aero.aeroview [Laufordner]

Links Generation und Variante, in der Mitte die Bilder aus Star-CCM+
(Velocity, CpT, Netz, Geometrie, Netzdetails, Residuen), rechts die Kennwerte, die
Geometrie und die Winkel. Reiter "Verlauf": wie sich die Studie ueber die
Generationen entwickelt. Reiter "Neuer Lauf" (19.11.2026): einen Lauf mit
Phis Framework einstellen, die erste Generation ansehen und austauschen,
starten, beobachten, abbrechen (lauf_seite.py, fse_aero/dd_lauf.py).
Dark (wirklich schwarz) oder Light.

Tasten:  links/rechts  Variante      hoch/runter  Bildart
         Bild auf/ab   Generation    N            nah / Nachlauf
         A             als Vergleich merken      V          nebeneinander / einzeln
         Leertaste     einzeln: A <-> aktuell    Esc        Vergleich beenden
         Mausrad       Zoom (bleibt beim Blaettern), Ziehen verschiebt, 0 / Doppelklick ganz
         T             Dark / Light
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import (QObject, QRectF, QRunnable, QSettings, QSize, QStandardPaths, Qt,
                            QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QImage,
                           QImageReader, QKeySequence, QPainter, QPainterPath, QPen, QPixmap,
                           QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QScrollArea,
                               QSizePolicy, QSplitter, QStackedWidget, QStyle,
                               QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

from . import anpassung, daten, theme

ASSETS = Path(__file__).resolve().parent / "assets"
WURZEL = Path(__file__).resolve().parents[2]
F: theme.Farben = theme.DUNKEL          # aktuelles Farbschema (fuer Delegate und Diagramme)

# Seiten (Reiter) - 22.11.2026: alles in einem Fenster
SEITEN = ["Varianten", "Verlauf", "Statistik", "Läufe vergleichen", "Ergebnistabelle", "Neuer Lauf", "Tests"]
(SEITE_VARIANTEN, SEITE_VERLAUF, SEITE_STATISTIK, SEITE_VERGLEICH, SEITE_TABELLE, SEITE_NEU,
 SEITE_TESTS) = range(7)
TITEL = "Aero-Tool"
UNTERTITEL = "Aerodynamics Viewer  ·  2D-Frontflügel  ·  Varianten, Statistik, Ergebnisse"


def _zahl(w, stellen=3, einheit=""):
    if not isinstance(w, (int, float)):
        return "–"
    return f"{w:.{stellen}f}".replace(".", ",") + einheit


# ----------------------------------------------------------------------
# Bausteine
# ----------------------------------------------------------------------

class Segmente(QWidget):
    """Eine Reihe Knoepfe, von denen genau einer gewaehlt ist."""
    gewaehlt = Signal(object)

    def __init__(self, parent=None, je_zeile: int | None = None):
        super().__init__(parent)
        self.setObjectName("segmente")
        self.setAttribute(Qt.WA_StyledBackground, True)
        # je_zeile: hoechstens so viele Knoepfe nebeneinander, dann naechste Zeile
        # (Generationen: ab 6 Generationen passten die Knoepfe nicht mehr hin)
        self._je_zeile = je_zeile
        self._lay = QGridLayout(self) if je_zeile else QHBoxLayout(self)
        self._lay.setContentsMargins(3, 3, 3, 3)
        self._lay.setSpacing(2)
        self._knoepfe: list[tuple[object, QPushButton]] = []
        self._wert = None

    def setzen(self, eintraege: list[tuple[object, str]], wert=None, gesperrt=()):
        for _, k in self._knoepfe:
            self._lay.removeWidget(k)
            k.hide()
            k.deleteLater()
        self._knoepfe = []
        for schluessel, text in eintraege:
            k = QPushButton(text)
            k.setProperty("segment", True)
            k.setCheckable(True)
            k.setCursor(Qt.PointingHandCursor)
            k.setFocusPolicy(Qt.NoFocus)
            k.setEnabled(schluessel not in gesperrt)
            k.clicked.connect(lambda _=False, s=schluessel: self.waehlen(s, melden=True))
            if self._je_zeile:
                n = len(self._knoepfe)
                self._lay.addWidget(k, n // self._je_zeile, n % self._je_zeile)
            else:
                self._lay.addWidget(k)
            self._knoepfe.append((schluessel, k))
        self.waehlen(wert if wert is not None else (eintraege[0][0] if eintraege else None))

    def waehlen(self, schluessel, melden=False):
        self._wert = schluessel
        for s, k in self._knoepfe:
            k.setChecked(s == schluessel)
        if melden:
            self.gewaehlt.emit(schluessel)

    def wert(self):
        return self._wert

    def werte(self):
        return [s for s, k in self._knoepfe if k.isEnabled()]


class Kpi(QWidget):
    def __init__(self, titel: str):
        super().__init__()
        self.setObjectName("kpi")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        self.titel = QLabel(titel, objectName="kpi_titel")
        self.wert = QLabel("–", objectName="kpi_wert")
        self.unter = QLabel("", objectName="kpi_unter")
        for w in (self.titel, self.wert, self.unter):
            lay.addWidget(w)

    def setzen(self, wert: str, unter: str = "", farbe: str | None = None):
        self.wert.setText(wert)
        self.unter.setText(unter)
        self.wert.setStyleSheet(f"color: {farbe};" if farbe else "")


def _vektor_anhaengen(bild: QImage, fig) -> None:
    """Die Grafik zusaetzlich als SVG (Vektor) an das Bild haengen (25.11.2026,
    Marco: Cp-Plots beim Hineinzoomen unscharf). Die Bildflaeche zeichnet beim
    Zoomen die Vektorgrafik statt die Pixel zu vergroessern - scharf bis 1200 %."""
    import io
    try:
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        puffer = io.BytesIO()
        fig.savefig(puffer, format="svg", facecolor=fig.get_facecolor())
        daten_svg = puffer.getvalue()
        renderer = QSvgRenderer(QByteArray(daten_svg))
        if renderer.isValid():
            bild.vektor = renderer
            bild.vektor_daten = daten_svg
    except Exception:                        # noqa: BLE001 - dann eben nur Pixel
        pass


class Bildflaeche(QWidget):
    """Zeigt ein Bild formatfuellend mit Beschriftung oben links.

    Mausrad zoomt (dort, wo die Maus steht), Ziehen verschiebt, Doppelklick
    zeigt wieder das ganze Bild. Der Ausschnitt bleibt beim Blaettern durch
    die Varianten stehen - so sieht man z. B. den Spalt bei allen Varianten
    gleich gross. Zwei Flaechen nebeneinander koppeln sich ueber "blick"."""

    blick = Signal(float, float, float)        # Zoom, Mitte x, Mitte y (0..1 im Bild)
    menue = Signal(object, object)             # (diese Flaeche, globale Position) - Rechtsklick
    ZOOM_MAX = 12.0

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._bild: QImage | None = None
        self._text = ""
        self._marke = ""
        self._marke_farbe: str | None = None
        self._hinweis = "Kein Lauf geladen"
        self._zoom, self._mx, self._my = 1.0, 0.5, 0.5
        self._ziehen = None
        self.quelle: Path | None = None        # Bilddatei (fuer "Original kopieren/oeffnen")
        self.variante = None                   # gezeigte Variante (fuer "Ordner oeffnen")

    def zeigen(self, bild: QImage | None, text: str, marke: str = "", hinweis: str = "",
               marke_farbe: str | None = None):
        self._bild, self._text, self._marke, self._hinweis = bild, text, marke, hinweis
        self._marke_farbe = marke_farbe
        self._begrenzen()
        self.update()

    # -- Zoom und Verschieben --------------------------------------------
    def zurueck(self, melden=True):
        self.set_blick(1.0, 0.5, 0.5, melden=melden)

    def set_blick(self, zoom: float, mx: float, my: float, melden=False):
        self._zoom, self._mx, self._my = zoom, mx, my
        self._begrenzen()
        self.setCursor(Qt.OpenHandCursor if self._zoom > 1.001 else Qt.ArrowCursor)
        self.update()
        if melden:
            self.blick.emit(self._zoom, self._mx, self._my)

    def _masse(self):
        """(Massstab, Bildbreite, Bildhoehe) - Massstab inkl. Zoom."""
        if self._bild is None or self._bild.isNull():
            return None
        iw, ih = self._bild.width(), self._bild.height()
        passend = min(self.width() / max(iw, 1), self.height() / max(ih, 1))
        return passend * self._zoom, iw, ih

    def _begrenzen(self):
        self._zoom = max(1.0, min(self.ZOOM_MAX, self._zoom))
        m = self._masse()
        if not m:
            return
        s, iw, ih = m
        for attr, laenge, platz in (("_mx", iw * s, self.width()), ("_my", ih * s, self.height())):
            if laenge <= platz:
                setattr(self, attr, 0.5)
            else:
                rand = platz / (2 * laenge)
                setattr(self, attr, max(rand, min(1 - rand, getattr(self, attr))))

    def _zielrechteck(self) -> QRectF | None:
        m = self._masse()
        if not m:
            return None
        s, iw, ih = m
        return QRectF(self.width() / 2 - self._mx * iw * s, self.height() / 2 - self._my * ih * s,
                      iw * s, ih * s)

    def wheelEvent(self, ev):
        r = self._zielrechteck()
        if r is None:
            return
        pos = ev.position()
        # Bildpunkt unter der Maus festhalten
        bx, by = (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()
        faktor = 1.25 ** (ev.angleDelta().y() / 120)
        neu = max(1.0, min(self.ZOOM_MAX, self._zoom * faktor))
        if abs(neu - self._zoom) < 1e-6:
            return
        s_neu = r.width() / self._bild.width() * neu / self._zoom
        mx = bx - (pos.x() - self.width() / 2) / (self._bild.width() * s_neu)
        my = by - (pos.y() - self.height() / 2) / (self._bild.height() * s_neu)
        self.set_blick(neu, mx, my, melden=True)

    def contextMenuEvent(self, ev):
        self.menue.emit(self, ev.globalPos())

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._zoom > 1.001:
            self._ziehen = (ev.position(), self._mx, self._my)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        r = self._zielrechteck()
        if self._ziehen and r is not None:
            start, mx, my = self._ziehen
            d = ev.position() - start
            self.set_blick(self._zoom, mx - d.x() / r.width(), my - d.y() / r.height(),
                           melden=True)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, _ev):
        self._ziehen = None
        self.setCursor(Qt.OpenHandCursor if self._zoom > 1.001 else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, _ev):
        self.zurueck()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._begrenzen()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        pfad = QPainterPath()
        pfad.addRoundedRect(r, 14, 14)
        p.setClipPath(pfad)
        p.fillRect(r, QColor(F.bildgrund))
        ziel = self._zielrechteck()
        vektor = getattr(self._bild, "vektor", None) if self._bild is not None else None
        if ziel is not None and vektor is not None and self._zoom > 1.001:
            vektor.render(p, QRectF(ziel))     # Cp-/Wand-/Profil-Grafik: scharf in jeder Zoomstufe
        elif ziel is not None:
            p.drawImage(ziel, self._bild)
        else:
            p.setPen(QColor(F.text_3))
            p.drawText(self.rect(), Qt.AlignCenter, self._hinweis or "Kein Bild")
        p.setClipping(False)
        p.setPen(QPen(QColor(F.linie), 1))
        p.drawRoundedRect(r, 14, 14)
        rechts = self.width() - 14
        if self._marke:
            fm = QFontMetrics(self._schrift(True))
            b = fm.horizontalAdvance(self._marke) + 24
            farbe = QColor(self._marke_farbe or F.akzent)
            self._pille(p, rechts - b, 14, self._marke, farbe, QColor(F.akzent_text), fett=True)
            rechts -= b + 8
        if self._text:
            # Text kuerzen, wenn das Bild schmal ist (zwei Bilder nebeneinander)
            fm = QFontMetrics(self._schrift())
            text = fm.elidedText(self._text, Qt.ElideRight, max(60, int(rechts - 14 - 24)))
            self._pille(p, 14, 14, text, QColor(0, 0, 0, 170), QColor("#ffffff"))
        if ziel is not None and self._zoom > 1.001:
            fm = QFontMetrics(self._schrift())
            t = f"{self._zoom * 100:.0f} %  ·  Doppelklick: ganzes Bild"
            self._pille(p, 14, self.height() - fm.height() - 26, t, QColor(0, 0, 0, 150),
                        QColor("#ffffff"))
        p.end()

    def _schrift(self, fett=False):
        s = QFont(self.font())
        s.setPointSizeF(9.5)
        s.setWeight(QFont.DemiBold if fett else QFont.Medium)
        return s

    def _pille(self, p, x, y, text, grund, schrift, fett=False):
        p.setFont(self._schrift(fett))
        fm = QFontMetrics(p.font())
        b, h = fm.horizontalAdvance(text) + 24, fm.height() + 12
        p.setPen(Qt.NoPen)
        p.setBrush(grund)
        p.drawRoundedRect(QRectF(x, y, b, h), h / 2, h / 2)
        p.setPen(schrift)
        p.drawText(QRectF(x, y, b, h), Qt.AlignCenter, text)


class VariantenDelegate(QStyledItemDelegate):
    """Zeichnet eine Variante als Karte in der Liste."""
    HOEHE = 74

    def sizeHint(self, _opt, _idx):
        return QSize(220, self.HOEHE)

    def paint(self, p: QPainter, opt, idx):
        v: daten.Variante = idx.data(Qt.UserRole)
        if v is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(2, 3, -4, -3)
        gewaehlt = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        p.setPen(QPen(QColor(F.akzent if gewaehlt else F.linie), 1.6 if gewaehlt else 1))
        p.setBrush(QColor(F.karte_hover if (gewaehlt or hover) else F.karte))
        p.drawRoundedRect(r, 12, 12)

        status = F.gut if v.zulaessig else (F.schlecht if v.zulaessig is False else F.text_3)
        if not v.gerechnet:
            status = F.text_3
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(status))
        p.drawEllipse(QRectF(r.left() + 14, r.top() + 17, 8, 8))

        s = QFont(opt.font)
        s.setPointSizeF(10)
        s.setWeight(QFont.DemiBold)
        p.setFont(s)
        p.setPen(QColor(F.text))
        p.drawText(QRectF(r.left() + 30, r.top() + 9, 140, 22), Qt.AlignVCenter, v.kennung)

        if v.platz:
            text = f"Platz {v.platz}"
            s2 = QFont(s)
            s2.setPointSizeF(8.5)
            p.setFont(s2)
            b = QFontMetrics(s2).horizontalAdvance(text) + 16
            rr = QRectF(r.right() - b - 10, r.top() + 10, b, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(F.akzent if v.platz == 1 else F.linie))
            p.drawRoundedRect(rr, 10, 10)
            p.setPen(QColor(F.akzent_text if v.platz == 1 else F.text_2))
            p.drawText(rr, Qt.AlignCenter, text)
        elif v.uebernommen_von:
            s2 = QFont(s)
            s2.setPointSizeF(8.5)
            s2.setWeight(QFont.Normal)
            p.setFont(s2)
            p.setPen(QColor(F.text_3))
            p.drawText(QRectF(r.right() - 130, r.top() + 10, 120, 20),
                       Qt.AlignRight | Qt.AlignVCenter, f"= {v.uebernommen_von}")

        s3 = QFont(opt.font)
        s3.setPointSizeF(15)
        s3.setWeight(QFont.DemiBold)
        p.setFont(s3)
        p.setPen(QColor(F.text))
        a = _zahl(v.abtrieb, 2) if v.gerechnet else "–"
        p.drawText(QRectF(r.left() + 30, r.top() + 34, 90, 28), Qt.AlignVCenter, a)
        s4 = QFont(opt.font)
        s4.setPointSizeF(9)
        p.setFont(s4)
        p.setPen(QColor(F.text_2))
        rest = (f"Abtrieb   ·   Cd {_zahl(v.widerstand, 3)}" if v.gerechnet
                else str(v.werte.get("status", "nicht gerechnet")))
        p.drawText(QRectF(r.left() + 96, r.top() + 34, r.width() - 100, 28),
                   Qt.AlignVCenter, rest)
        p.restore()


class Tabelle(QTableWidget):
    def __init__(self, spalten: list[str]):
        super().__init__(0, len(spalten))
        self.setHorizontalHeaderLabels(spalten)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideNone)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        h = self.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Stretch)
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    def fuellen(self, zeilen: list[list[tuple[str, str | None]]]):
        self.setRowCount(len(zeilen))
        for i, zeile in enumerate(zeilen):
            for j, (text, farbe) in enumerate(zeile):
                it = QTableWidgetItem(text)
                it.setTextAlignment((Qt.AlignLeft if j == 0 else Qt.AlignRight) | Qt.AlignVCenter)
                if farbe:
                    it.setForeground(QColor(farbe))
                self.setItem(i, j, it)
        self.resizeRowsToContents()
        h = self.horizontalHeader().height() + sum(self.rowHeight(i) for i in range(self.rowCount()))
        self.setFixedHeight(h + 4)


def _panel() -> tuple[QWidget, QVBoxLayout]:
    w = QWidget(objectName="panel")
    w.setAttribute(Qt.WA_StyledBackground, True)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    return w, lay


# ----------------------------------------------------------------------
# Verlauf (Diagramme)
# ----------------------------------------------------------------------

class Verlauf(QWidget):
    """Reiter "Verlauf": vier Diagramme zur Studie - ein Klick auf einen Punkt
    waehlt die Variante, ein Doppelklick oeffnet sie im Reiter "Varianten".
    Oben lassen sich ausserdem die Ergebnisbilder aus Phis Framework zeigen
    (03_Ergebnisse/Convergence.png usw.)."""

    gewaehlt = Signal(object, bool)            # (Variante, Doppelklick)

    def __init__(self):
        super().__init__(objectName="transparent")
        import matplotlib
        matplotlib.use("QtAgg")
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self._Figure, self._Canvas = Figure, FigureCanvasQTAgg
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(10)
        kopf = QHBoxLayout()
        self.ansicht = Segmente()
        self.ansicht.gewaehlt.connect(self._ansicht_gewaehlt)
        kopf.addWidget(self.ansicht)
        self.hinweis = QLabel("Klick auf einen Punkt wählt die Variante, Doppelklick öffnet sie "
                              "im Reiter Varianten.", objectName="leise")
        kopf.addWidget(self.hinweis)
        kopf.addStretch(1)
        aussen.addLayout(kopf)
        self.stapel = QStackedWidget()
        aussen.addWidget(self.stapel, 1)
        raster = QWidget(objectName="transparent")
        lay = QGridLayout(raster)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.felder = []
        titel = ["Nutzbarer Abtrieb je Generation", "Widerstand je Generation",
                 "Abtrieb gegen Widerstand", "Konvergenz der gewählten Variante (Cl)"]
        for i, t in enumerate(titel):
            w, l = _panel()
            l.addWidget(QLabel(t.upper(), objectName="abschnitt"))
            fig = Figure(figsize=(5, 3), dpi=100)
            c = FigureCanvasQTAgg(fig)
            c.setStyleSheet("background: transparent;")
            c.mpl_connect("button_press_event", self._klick)
            l.addWidget(c, 1)
            lay.addWidget(w, i // 2, i % 2)
            self.felder.append((fig, c))
        self.stapel.addWidget(raster)
        self.bild = Bildflaeche()
        self.stapel.addWidget(self.bild)
        # Vielfalt (21.11.2026): Abstammung, Unterschied, Streuung je Gengruppe
        w, l = _panel()
        self.vielfalt_fig = Figure(figsize=(10, 6), dpi=100)
        self.vielfalt_canvas = FigureCanvasQTAgg(self.vielfalt_fig)
        self.vielfalt_canvas.setStyleSheet("background: transparent;")
        l.addWidget(self.vielfalt_canvas, 1)
        self.stapel.addWidget(w)
        self.lauf: daten.Lauf | None = None
        self.variante: daten.Variante | None = None
        self._punkte: dict = {}                # Achse -> [(x, y, Variante)]
        self._markierungen: list = []          # (Ring-Artist, Variante -> (x, y))

    # -- Ergebnisbilder aus Phis Framework -------------------------------------
    def _ansicht_gewaehlt(self, schl):
        if schl == "diagramme":
            self.stapel.setCurrentIndex(0)
            self.hinweis.show()
            return
        if schl == "vielfalt":
            self.stapel.setCurrentIndex(2)
            self.hinweis.hide()
            self._vielfalt_zeichnen()
            return
        self.stapel.setCurrentIndex(1)
        self.hinweis.hide()
        bild = QImage(str(schl))
        self.bild.zeigen(bild if not bild.isNull() else None, Path(schl).name,
                         hinweis="Bild lässt sich nicht lesen")
        self.bild.quelle = Path(schl)

    def _ansichten(self, lauf):
        bilder = lauf.ergebnisbilder() if lauf else []
        alt = self.ansicht.wert()
        eintraege = [("diagramme", "Diagramme")]
        if lauf is not None and lauf.dd:
            eintraege.append(("vielfalt", "Vielfalt"))
        eintraege += [(str(b), b.stem.replace("_", " ") + " (Phi)") for b in bilder]
        werte = [e[0] for e in eintraege]
        self.ansicht.setzen(eintraege, alt if alt in werte else "diagramme")
        self.ansicht.setVisible(len(eintraege) > 1)
        self._ansicht_gewaehlt(self.ansicht.wert())

    def _vielfalt_zeichnen(self):
        """Genetische Vielfalt des Laufs (fse_aero.vielfalt): wie viele
        Startentwuerfe noch Nachkommen haben, wie verschieden die Varianten
        sind und welche Gene noch streuen."""
        from .. import vielfalt
        fig = self.vielfalt_fig
        fig.clear()
        fig.patch.set_facecolor(F.flaeche)
        v = vielfalt.lesen(self.lauf.ordner) if self.lauf is not None else None
        if v is None or len(v.generationen) < 1:
            fig.text(0.5, 0.5, "Für diesen Lauf gibt es noch keine Bewertungen "
                     "(03_Ergebnisse/evaluations.csv).", ha="center", va="center",
                     color=F.text_2, fontsize=10)
        else:
            try:
                vielfalt.figur(v, fig, farben={"grund": F.flaeche, "text": F.text,
                                               "text_2": F.text_2, "linie": F.linie,
                                               "akzent": F.akzent})
            except Exception as fehler:      # noqa: BLE001 - Anzeige statt Absturz
                fig.clear()
                fig.text(0.5, 0.5, f"Vielfalt nicht darstellbar: {fehler}", ha="center",
                         va="center", color=F.text_2, fontsize=10)
        self.vielfalt_canvas.draw_idle()

    # -- Klick auf einen Punkt ---------------------------------------------------
    def _merken(self, ax, xs, ys, vs):
        self._punkte.setdefault(ax, []).extend(
            (float(x), float(y), v) for x, y, v in zip(xs, ys, vs)
            if isinstance(x, (int, float)) and isinstance(y, (int, float)))

    def _klick(self, ereignis):
        ax = ereignis.inaxes
        if ax is None or ax not in self._punkte or ereignis.button != 1:
            return
        bester, abstand = None, 18.0           # hoechstens 18 Pixel daneben
        for x, y, v in self._punkte[ax]:
            px, py = ax.transData.transform((x, y))
            d = ((px - ereignis.x) ** 2 + (py - ereignis.y) ** 2) ** 0.5
            if d < abstand:
                bester, abstand = v, d
        if bester is not None:
            self.gewaehlt.emit(bester, bool(ereignis.dblclick))

    def zeichnen(self, lauf, variante):
        neu_lauf = lauf is not self.lauf
        self.lauf, self.variante = lauf, variante
        if neu_lauf:
            self._ansichten(lauf)
        # Nur eine andere Variante gewaehlt (Lauf und Farben gleich): nur die
        # Markierung verschieben und die Konvergenz neu zeichnen - schneller als
        # alle vier Diagramme neu aufzubauen (22.11.2026)
        schl = (id(lauf), F.name)
        if not neu_lauf and schl == getattr(self, "_gezeichnet", None) and self._markierungen:
            self._markieren()
            return
        self._gezeichnet = schl
        self._markierungen = []
        self._punkte = {}
        for fig, c in self.felder:
            fig.clear()
            fig.patch.set_facecolor(F.flaeche)
        if lauf and lauf.varianten:
            self._je_generation(self.felder[0][0], lambda v: v.abtrieb, "Abtrieb (nutzbar)",
                                ziel=lauf.ziel, groesser_besser=True)
            self._je_generation(self.felder[1][0], lambda v: v.widerstand, "Widerstand Cd",
                                groesser_besser=False)
            self._streu(self.felder[2][0])
            self._konvergenz(self.felder[3][0])
            self._markieren(zeichnen=False)
        for fig, c in self.felder:
            c.draw_idle()

    def _markieren(self, zeichnen=True):
        """Ring um die gewaehlte Variante in den ersten drei Diagrammen."""
        for m, xy in self._markierungen:
            x, y = xy(self.variante) if self.variante else (None, None)
            ok = isinstance(x, (int, float)) and isinstance(y, (int, float))
            m.set_offsets(np.array([[x, y]], dtype=float) if ok else np.empty((0, 2)))
        if zeichnen:
            fig, c = self.felder[3]
            fig.clear()
            fig.patch.set_facecolor(F.flaeche)
            if self.lauf and self.lauf.varianten:
                self._konvergenz(fig)
            for fig, c in self.felder:
                c.draw_idle()

    def _achse(self, fig):
        ax = fig.add_subplot(111)
        ax.set_facecolor(F.flaeche)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(F.linie_stark)
        ax.tick_params(colors=F.text_2, labelsize=9)
        ax.grid(True, color=F.linie, linewidth=0.8)
        ax.set_axisbelow(True)
        fig.subplots_adjust(left=0.13, right=0.97, top=0.95, bottom=0.17)
        return ax

    def _gerechnete(self):
        return [v for v in self.lauf.varianten if v.gerechnet and not v.uebernommen_von]

    def _beste(self, g):
        """Die nach Rang beste Variante, die in Generation g lebt (auch uebernommene)."""
        nach_kennung = {v.kennung: v for v in self.lauf.varianten}
        kandidaten = []
        for v in self.lauf.in_generation(g):
            original = nach_kennung.get(v.uebernommen_von, v) if v.uebernommen_von else v
            if original.platz:
                kandidaten.append(original)
        return min(kandidaten, key=lambda v: v.platz) if kandidaten else None

    def _je_generation(self, fig, wert, name, ziel=None, groesser_besser=True):
        ax = self._achse(fig)
        gens = self.lauf.generationen
        beste, mittel, gens_mit = [], [], []    # nur Generationen mit Werten (sonst ungleich lang)
        for g in gens:
            werte = [wert(v) for v in self.lauf.in_generation(g) if v.gerechnet and wert(v) is not None]
            neu_v = [v for v in self.lauf.in_generation(g)
                     if v.gerechnet and not v.uebernommen_von and wert(v) is not None]
            neu = [wert(v) for v in neu_v]
            ax.scatter([g] * len(neu), neu, s=22, color=F.text_3, zorder=2, linewidths=0)
            self._merken(ax, [g] * len(neu), neu, neu_v)
            b = self._beste(g)
            if werte and b is not None and wert(b) is not None:
                beste.append(wert(b))
                mittel.append(sum(werte) / len(werte))
                gens_mit.append(g)
        ax.plot(gens_mit, mittel, color=F.marke, linewidth=2, marker="o", markersize=5, label="Mittel")
        ax.plot(gens_mit, beste, color=F.akzent, linewidth=2.6, marker="o", markersize=7, label="Beste (Rang 1 der Generation)")
        if ziel is not None:
            ax.axhline(ziel, color=F.gut, linestyle=(0, (5, 4)), linewidth=1.4)
            ax.text(gens[0], ziel, "  Ziel", color=F.gut, va="bottom", fontsize=9)
        m = ax.scatter([], [], s=110, facecolors="none", edgecolors=F.text, linewidths=1.6, zorder=4)
        self._markierungen.append((m, lambda v: (v.generation, wert(v))))
        ax.set_xticks(gens, [f"G{g}" for g in gens])
        ax.set_ylabel(name, color=F.text_2, fontsize=9)
        leg = ax.legend(frameon=False, fontsize=9, loc="best")
        for t in leg.get_texts():
            t.set_color(F.text_2)

    def _streu(self, fig):
        ax = self._achse(fig)
        import matplotlib
        gens = self.lauf.generationen
        karte = matplotlib.colormaps["plasma"]
        for i, g in enumerate(gens):
            vs = [v for v in self._gerechnete() if v.generation == g and v.abtrieb is not None]
            farbe = karte(0.15 + 0.7 * i / max(1, len(gens) - 1))
            ax.scatter([v.widerstand for v in vs], [v.abtrieb for v in vs], s=46, color=farbe,
                       label=f"G{g}", edgecolors="none", zorder=3)
            self._merken(ax, [v.widerstand for v in vs], [v.abtrieb for v in vs], vs)
        m = ax.scatter([], [], s=150, facecolors="none", edgecolors=F.text, linewidths=1.6, zorder=4)
        self._markierungen.append((m, lambda v: (v.widerstand, v.abtrieb)))
        if self.lauf.ziel is not None:
            ax.axhline(self.lauf.ziel, color=F.gut, linestyle=(0, (5, 4)), linewidth=1.4)
        ax.set_xlabel("Widerstand Cd", color=F.text_2, fontsize=9)
        ax.set_ylabel("Abtrieb (nutzbar)", color=F.text_2, fontsize=9)
        leg = ax.legend(frameon=False, fontsize=9, loc="lower right")
        for t in leg.get_texts():
            t.set_color(F.text_2)

    def _konvergenz(self, fig):
        ax = self._achse(fig)
        v = self.variante
        gezeichnet = False
        if v:
            winkel = [z.get("winkel_grad") for z in v.winkel] or [None]
            farben = [F.marke, F.akzent, F.gut, F.warnung, F.schlecht]
            for k, w in enumerate(winkel, start=1):
                xs, ys = v.verlauf("cl", f"AOA_{k:02d}")
                if not xs:
                    continue
                ys = [-y for y in ys]                       # Abtrieb positiv
                beschr = (("0°" if abs(w) < 1e-9 else f"{w:+g}°") if isinstance(w, float)
                          else f"AOA_{k:02d}")
                ax.plot(xs, ys, color=farben[(k - 1) % len(farben)], linewidth=1.4, label=beschr)
                gezeichnet = True
            if gezeichnet:
                alle = [y for line in ax.get_lines() for y in line.get_ydata()[len(line.get_ydata()) // 5:]]
                if alle:
                    lo, hi = min(alle), max(alle)
                    rand = 0.15 * (hi - lo or 1)
                    ax.set_ylim(lo - rand, hi + rand)
                ax.set_xlabel("Iteration", color=F.text_2, fontsize=9)
                ax.set_ylabel("Abtrieb (−Cl)", color=F.text_2, fontsize=9)
                leg = ax.legend(frameon=False, fontsize=9, loc="lower right")
                for t in leg.get_texts():
                    t.set_color(F.text_2)
        if not gezeichnet:
            ax.text(0.5, 0.5, "Kein Verlauf für diese Variante", ha="center", va="center",
                    color=F.text_3, transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])


# ----------------------------------------------------------------------
# Bedienungshilfe (Tastenkarte)
# ----------------------------------------------------------------------

TASTEN = [
    ("Varianten und Bilder", [
        (["←", "→"], "Vorige / nächste Variante – die Bildart bleibt gleich"),
        (["↑", "↓"], "Bildart wechseln: Velocity, CpT, Netz, Geometrie, Netzdetails, Residuen"),
        (["Bild ↑", "Bild ↓"], "Vorige / nächste Generation"),
        (["N"], "Zwischen nah und Nachlauf umschalten"),
        (["W"], "Nächster Anstellwinkel (die Bildart bleibt gleich)"),
        (["1", "2", "3"], "Anstellwinkel direkt wählen, von links gezählt"),
    ]),
    ("Zwei Varianten vergleichen", [
        (["A"], "Aktuelle Variante als Vergleich A merken – A bleibt, auch wenn du die "
                "Studie wechselst"),
        (["V"], "A und aktuelle Variante nebeneinander / einzeln"),
        (["Leertaste"], "Einzeln: zwischen A und der aktuellen Variante hin- und herschalten"),
        (["Esc"], "Vergleich beenden (A vergessen)"),
    ]),
    ("Bild", [
        (["Mausrad"], "Hineinzoomen, dort wo die Maus steht – bleibt beim Blättern stehen"),
        (["Ziehen"], "Ausschnitt verschieben (beide Bilder nebeneinander gemeinsam)"),
        (["Doppelklick", "0"], "Wieder das ganze Bild"),
        (["Strg", "C"], "Bild kopieren, so wie du es siehst (auch beide nebeneinander)"),
        (["Strg", "S"], "Bild als PNG speichern"),
        (["Rechtsklick"], "Originalbild kopieren/öffnen, Ordner der Variante öffnen"),
    ]),
    ("Reiter Verlauf, Statistik, Tabelle", [
        (["Klick"], "Verlauf und Statistik (Abtrieb / Widerstand): Klick auf einen Punkt wählt die "
                    "Variante, Doppelklick zeigt ihre Bilder"),
        (["Doppelklick"], "Ergebnistabelle: zeigt die Variante der Zeile; Spaltenkopf sortiert"),
        (["Excel"], "Ergebnistabelle: „Excel erstellen“ schreibt alle Läufe in eine Excel-Datei"),
    ]),
    ("Allgemein", [
        (["F5"], "Neu laden – passiert auch von selbst alle 20 Sekunden, wenn neue "
                 "Ergebnisse da sind"),
        (["T"], "Dark / Light umschalten"),
        (["F1"], "Diese Übersicht ein- und ausblenden"),
        (["Esc"], "Übersicht schließen"),
    ]),
]


class Hilfe(QWidget):
    """Halbtransparente Ebene ueber dem Fenster mit allen Tasten."""

    def __init__(self, parent):
        super().__init__(parent)
        self.hide()
        aussen = QVBoxLayout(self)
        aussen.setAlignment(Qt.AlignCenter)
        self.karte = QWidget(objectName="hilfekarte")
        self.karte.setAttribute(Qt.WA_StyledBackground, True)
        self.karte.setFixedWidth(640)
        # rollbar, falls das Fenster niedriger ist als die Karte (Laptop mit 125 % Skalierung)
        self.rolle = QScrollArea()
        self.rolle.setWidgetResizable(True)
        self.rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rolle.setFrameShape(QFrame.NoFrame)
        self.rolle.setStyleSheet("QScrollArea { background: transparent; }")
        self.rolle.setWidget(self.karte)
        self.rolle.setFixedWidth(656)
        aussen.addWidget(self.rolle, 0, Qt.AlignCenter)
        self._bauen()

    def _bauen(self):
        lay = QVBoxLayout(self.karte)
        lay.setContentsMargins(30, 26, 30, 24)
        lay.setSpacing(8)
        kopf = QHBoxLayout()
        kopf.addWidget(QLabel("Bedienung", objectName="titel"))
        kopf.addStretch(1)
        zu = QPushButton("Schließen")
        zu.setCursor(Qt.PointingHandCursor)
        zu.setFocusPolicy(Qt.NoFocus)
        zu.clicked.connect(self.hide)
        kopf.addWidget(zu)
        lay.addLayout(kopf)
        unter = QLabel("Alles geht auch mit der Maus – mit diesen Tasten geht es schneller.",
                       objectName="gedaempft")
        unter.setWordWrap(True)
        lay.addWidget(unter)
        for gruppe, zeilen in TASTEN:
            lay.addSpacing(10)
            lay.addWidget(QLabel(gruppe.upper(), objectName="abschnitt"))
            for tasten, text in zeilen:
                z = QHBoxLayout()
                z.setSpacing(6)
                kappen = QWidget(objectName="transparent")
                kappen.setFixedWidth(170)
                kl = QHBoxLayout(kappen)
                kl.setContentsMargins(0, 0, 0, 0)
                kl.setSpacing(6)
                for t in tasten:
                    kl.addWidget(QLabel(t, objectName="taste"))
                kl.addStretch(1)
                z.addWidget(kappen)
                beschr = QLabel(text)
                beschr.setWordWrap(True)
                z.addWidget(beschr, 1)
                lay.addLayout(z)
        lay.addSpacing(8)
        lay.addWidget(QLabel("Die Pfeile gehen durch die Liste links: Steht oben „G3“, bleibst du "
                             "in Generation 3 – mit „Alle“ durch alle Varianten.",
                             objectName="leise", wordWrap=True))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 190 if F.dunkel else 110))
        p.end()

    def umschalten(self):
        self.hide() if self.isVisible() else self.zeigen()

    def zeigen(self):
        self.setGeometry(self.parentWidget().rect())
        breite = max(320, min(640, self.parentWidget().width() - 40))   # kleine Bildschirme
        self.karte.setFixedWidth(breite)
        self.rolle.setFixedWidth(breite + 16)
        self.rolle.setFixedHeight(min(self.karte.sizeHint().height() + 4,
                                      max(200, self.parentWidget().height() - 40)))
        self.raise_()
        self.show()

    def mousePressEvent(self, ev):
        if not self.karte.geometry().contains(ev.position().toPoint()):
            self.hide()


# ----------------------------------------------------------------------
# Hauptfenster
# ----------------------------------------------------------------------

def _laufzeit(ordnername: str) -> str:
    """21-11-2026_08-52-14_Optimization -> 21.11.2026 08:52 (kuerzer in der Auswahl)."""
    import re
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})_(\d{2})-(\d{2})-\d{2}_Optimization$", ordnername)
    return f"{m[1]}.{m[2]}.{m[3]} {m[4]}:{m[5]}" if m else ordnername


def _bild_lesen(schl: str) -> QImage | None:
    """Bild lesen, sehr grosse auf 2400 px verkleinert (geht auch im Hintergrund)."""
    r = QImageReader(schl)
    r.setAutoTransform(True)
    groesse = r.size()
    if groesse.isValid() and groesse.width() > 2400:
        r.setScaledSize(groesse.scaled(2400, 2400, Qt.KeepAspectRatio))
    bild = r.read()
    return None if bild.isNull() else bild


class _VorladeBote(QObject):
    fertig = Signal(str, object)


class _BildLeser(QRunnable):
    def __init__(self, bote: _VorladeBote, schl: str):
        super().__init__()
        self.bote, self.schl = bote, schl
        self.setAutoDelete(True)

    def run(self):
        try:
            bild = _bild_lesen(self.schl)
        except Exception:                            # noqa: BLE001
            bild = None
        self.bote.fertig.emit(self.schl, bild)


class AeroTool(QMainWindow):
    EINSTELLUNGEN = ("DeefholtDynamics", "AeroTool")     # Thema, letzter Lauf

    def __init__(self, start: Path | None = None):
        super().__init__()
        self.setWindowTitle(f"{TITEL} · Aerodynamics Viewer · Deefholt Dynamics")
        # Groesse kommt beim Zeigen aus dem Bildschirm (anpassung.fenster_einpassen,
        # Wunsch Marco 25.11.2026); hier nur ein Vorschlag fuer Pruefungen
        self.resize(1280, 800)
        self.setMinimumSize(anpassung.MINDEST)
        self.einst = QSettings(*self.EINSTELLUNGEN)
        self.lauf: daten.Lauf | None = None
        self.variante: daten.Variante | None = None
        self.vergleich: daten.Variante | None = None
        self.vergleich_lauf = ""             # Name der Studie, aus der A stammt
        self.zeige_vergleich = False         # Einzeln: gerade A zu sehen?
        self._cache: OrderedDict = OrderedDict()
        self._im_flug: set[str] = set()                 # Bilder, die gerade vorgeladen werden
        self._vorlade_bote = _VorladeBote(self)
        self._vorlade_bote.fertig.connect(self._vorgeladen)
        self._vorlade_pool = QThreadPool(self)
        self._vorlade_pool.setMaxThreadCount(2)
        self._bilderlisten: dict[str, list] = {}
        self._winkel_wunsch = None           # zuletzt bewusst gewaehlter Winkel
        self._blick_schluessel = None

        wurzel = QWidget(objectName="wurzel")
        self.setCentralWidget(wurzel)
        haupt = QVBoxLayout(wurzel)
        haupt.setContentsMargins(0, 0, 0, 0)
        haupt.setSpacing(0)
        haupt.addWidget(self._kopf())

        inhalt = QWidget(objectName="transparent")
        il = QVBoxLayout(inhalt)
        il.setContentsMargins(22, 6, 22, 18)
        il.setSpacing(12)
        reiter = QHBoxLayout()
        self.reiter = []
        for i, text in enumerate(SEITEN):
            k = QPushButton(text)
            k.setProperty("reiter", True)
            k.setCheckable(True)
            k.setCursor(Qt.PointingHandCursor)
            k.setFocusPolicy(Qt.NoFocus)
            k.clicked.connect(lambda _=False, n=i: self._seite(n))
            reiter.addWidget(k)
            self.reiter.append(k)
        reiter.addStretch(1)
        self.status = QLabel("", objectName="leise")
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        reiter.addWidget(self.status, 1)
        il.addLayout(reiter)
        self.seiten = QStackedWidget()
        rb = anpassung.rollbar                  # Sicherheitsnetz fuer kleine Bildschirme
        self.seiten.addWidget(rb(self._seite_varianten()))
        self.verlauf = Verlauf()
        self.verlauf.gewaehlt.connect(self._aus_verlauf)
        self.seiten.addWidget(rb(self.verlauf))
        # Statistik, Vergleich, Ergebnistabelle (22.11.2026) - rechnen im Hintergrund
        from .auswertung import Auswerter, StatistikSeite, TabellenSeite, VergleichSeite
        self.auswerter = Auswerter(self)
        self.statistik = StatistikSeite(lambda: F, self.auswerter)
        self.statistik.variante_gewaehlt.connect(self._kennung_waehlen)
        self.seiten.addWidget(rb(self.statistik))
        self.vergleich_seite = VergleichSeite(lambda: F, self.auswerter, self.einst)
        self.seiten.addWidget(rb(self.vergleich_seite))
        self.tabelle = TabellenSeite(lambda: F, self.auswerter)
        self.tabelle.variante_gewaehlt.connect(self._aus_tabelle)
        self.seiten.addWidget(rb(self.tabelle))
        from .lauf_seite import LaufSeite
        self.lauf_seite = LaufSeite(lambda: F, self.einst)
        self.lauf_seite.ergebnisse_ansehen.connect(self._lauf_ansehen)
        self.seiten.addWidget(rb(self.lauf_seite))
        # Tests und Studien starten (Wunsch Marco 25.11.2026)
        from .aufgaben_seite import AufgabenSeite
        self.aufgaben_seite = AufgabenSeite(lambda: F, self.einst,
                                            lambda: (self.lauf.ordner if self.lauf else None))
        self.seiten.addWidget(rb(self.aufgaben_seite))
        il.addWidget(self.seiten, 1)
        haupt.addWidget(inhalt, 1)

        self.hilfe = Hilfe(wurzel)
        self._tasten()
        self.thema(self.einst.value("thema", "dark"))
        self._seite(0)
        self._laeufe_suchen(start)
        # Automatisch neu laden (Wunsch Marco 19.11.2026): alle 20 s den
        # Fingerabdruck des Laufs pruefen - liest nur Zeitstempel, keine Inhalte.
        self.uhr = QTimer(self)
        self.uhr.setInterval(20_000)
        self.uhr.timeout.connect(self._uhr_tick)
        self.uhr.start()
        if not self.einst.value("hilfe_gesehen", False, type=bool):
            self.einst.setValue("hilfe_gesehen", True)
            self._hilfe_beim_start = True
        else:
            self._hilfe_beim_start = False

    def showEvent(self, ev):
        super().showEvent(ev)
        if getattr(self, "_hilfe_beim_start", False):
            self._hilfe_beim_start = False
            self.hilfe.zeigen()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._kopf_anpassen()
        if self.hilfe.isVisible():
            self.hilfe.zeigen()

    def closeEvent(self, ev):
        anpassung.geometrie_merken(self, self.einst)
        super().closeEvent(ev)

    def _kopf_anpassen(self):
        """Kopfzeile je nach Fensterbreite schmaler (kleine Bildschirme)."""
        b = self.width()
        self.untertitel.setVisible(b >= anpassung.KOPF_OHNE_UNTERTITEL)
        voll = b >= anpassung.KOPF_OHNE_WORTMARKE
        self.wortmarke.setVisible(voll)
        self.trenner.setVisible(voll)
        kurz = b < anpassung.KOPF_KURZE_KNOEPFE
        for k, lang, knapp in self._kopfknoepfe:
            k.setText(knapp if kurz else lang)

    # -- Aufbau ----------------------------------------------------------
    def _kopf(self):
        kopf = QWidget(objectName="kopf")
        kopf.setAttribute(Qt.WA_StyledBackground, True)
        kopf.setFixedHeight(76)
        # eigene kleine Mindestbreite: sonst koennte das Fenster nie schmal genug werden,
        # damit _kopf_anpassen() Untertitel/Wortmarke ausblendet und Knoepfe kuerzt
        kopf.setMinimumWidth(anpassung.MINDEST.width() - 40)
        lay = QHBoxLayout(kopf)
        lay.setContentsMargins(22, 10, 22, 10)
        lay.setSpacing(16)
        self.wortmarke = QLabel()
        lay.addWidget(self.wortmarke)
        trenner = QFrame()
        trenner.setFixedSize(1, 34)
        trenner.setObjectName("trenner")
        self.trenner = trenner
        lay.addWidget(trenner)
        tb = QVBoxLayout()
        tb.setSpacing(0)
        t = QLabel(TITEL, objectName="titel")
        u = QLabel(UNTERTITEL, objectName="untertitel")
        self.untertitel = u
        tb.addWidget(t)
        tb.addWidget(u)
        lay.addLayout(tb)
        lay.addStretch(1)
        self.laufwahl = QComboBox()
        self.laufwahl.setCursor(Qt.PointingHandCursor)
        self.laufwahl.setFocusPolicy(Qt.NoFocus)     # Pfeiltasten bleiben bei den Varianten
        # nicht breiter als noetig: lange Laufnamen werden gekuerzt (kleine Bildschirme)
        self.laufwahl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.laufwahl.setMinimumContentsLength(16)
        self.laufwahl.setMaximumWidth(380)
        self.laufwahl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.laufwahl.currentIndexChanged.connect(self._lauf_gewaehlt)
        lay.addWidget(self.laufwahl)
        self.neuknopf = QPushButton("↻  Neu laden")
        self.neuknopf.setCursor(Qt.PointingHandCursor)
        self.neuknopf.setFocusPolicy(Qt.NoFocus)
        self.neuknopf.setToolTip("F5 – das Tool schaut außerdem alle 20 Sekunden selbst nach, "
                                 "ob neue Ergebnisse da sind")
        self.neuknopf.clicked.connect(lambda: self._neu_laden(still=False))
        lay.addWidget(self.neuknopf)
        oeffnen = QPushButton("Ordner öffnen …")
        oeffnen.setCursor(Qt.PointingHandCursor)
        oeffnen.setFocusPolicy(Qt.NoFocus)
        oeffnen.clicked.connect(self._ordner_oeffnen)
        lay.addWidget(oeffnen)
        hilfe = QPushButton("Bedienung  (F1)")
        hilfe.setCursor(Qt.PointingHandCursor)
        hilfe.setFocusPolicy(Qt.NoFocus)
        hilfe.setToolTip("Alle Tasten auf einen Blick")
        hilfe.clicked.connect(lambda: self.hilfe.umschalten())
        lay.addWidget(hilfe)
        # (Knopf, langer Text, kurzer Text) - kurz bei schmalem Fenster
        self._kopfknoepfe = [(self.neuknopf, "↻  Neu laden", "↻"),
                             (oeffnen, "Ordner öffnen …", "Ordner …"),
                             (hilfe, "Bedienung  (F1)", "F1")]
        self.themenwahl = Segmente()
        self.themenwahl.setzen([("dark", "Dark"), ("light", "Light")])
        self.themenwahl.gewaehlt.connect(self.thema)
        lay.addWidget(self.themenwahl)
        return kopf

    def _seite_varianten(self):
        teiler = QSplitter(Qt.Horizontal)
        teiler.setHandleWidth(14)
        teiler.setChildrenCollapsible(False)

        # links: Generation + Varianten
        links, ll = _panel()
        links.setMinimumWidth(210)
        links.setMaximumWidth(340)
        ll.addWidget(QLabel("GENERATION", objectName="abschnitt"))
        self.genwahl = Segmente(je_zeile=5)
        self.genwahl.setToolTip("Generation – Tasten Bild ↑ / Bild ↓")
        self.genwahl.gewaehlt.connect(lambda _g: self._liste_fuellen())
        ll.addWidget(self.genwahl)
        kopf = QHBoxLayout()
        kopf.addWidget(QLabel("VARIANTEN", objectName="abschnitt"))
        kopf.addStretch(1)
        self.sortierung = Segmente()
        self.sortierung.setzen([("nummer", "Nr."), ("rang", "Rang")], "rang")
        self.sortierung.gewaehlt.connect(lambda _s: self._liste_fuellen())
        kopf.addWidget(self.sortierung)
        ll.addLayout(kopf)
        self.liste = QListWidget()
        self.liste.setItemDelegate(VariantenDelegate())
        self.liste.setMouseTracking(True)
        self.liste.setFocusPolicy(Qt.NoFocus)
        self.liste.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.liste.currentItemChanged.connect(self._variante_gewaehlt)
        ll.addWidget(self.liste, 1)
        legende = QLabel("●  erreicht das Ziel      ●  unter dem Ziel", objectName="leise")
        self.legende = legende
        ll.addWidget(legende)
        teiler.addWidget(links)

        # Mitte: Bild
        mitte, ml = _panel()
        # Knopfleiste ueber dem Bild bricht bei wenig Breite in eine zweite Zeile um
        leisten_feld = QWidget(objectName="transparent")
        leiste = anpassung.FlussLayout(leisten_feld, abstand=10, zeilenabstand=6)
        self.bildart = Segmente()
        self.bildart.setToolTip("Bildart – Tasten ↑ ↓")
        self.bildart.gewaehlt.connect(lambda _a: self._ansichten_setzen())
        leiste.addWidget(self.bildart)
        self.ansicht = Segmente()
        self.ansicht.setToolTip("Ausschnitt – Taste N")
        self.ansicht.gewaehlt.connect(lambda _a: self._bild_zeigen())
        leiste.addWidget(self.ansicht)
        self.winkelwahl = Segmente()
        self.winkelwahl.gewaehlt.connect(self._winkel_gewaehlt)
        leiste.addWidget(self.winkelwahl)
        self.vergleichknopf = QPushButton("Als Vergleich A merken")
        self.vergleichknopf.setCursor(Qt.PointingHandCursor)
        self.vergleichknopf.setFocusPolicy(Qt.NoFocus)
        self.vergleichknopf.clicked.connect(self._vergleich_merken)
        self.vergleichknopf.setToolTip("Taste A: diese Variante als Vergleich A merken. Danach "
                                       "durch die anderen blättern – A bleibt stehen.")
        leiste.addWidget(self.vergleichknopf)
        self.nachrechnenknopf = QPushButton("Nachrechnen (.sim) …")
        self.nachrechnenknopf.setCursor(Qt.PointingHandCursor)
        self.nachrechnenknopf.setFocusPolicy(Qt.NoFocus)
        self.nachrechnenknopf.clicked.connect(lambda: self._nachrechnen(self.variante))
        self.nachrechnenknopf.setToolTip("Diese Variante noch einmal mit Star-CCM+ rechnen und die "
                                         "Simulation (fall.sim) aufheben – zum Ansehen in Star-CCM+.")
        leiste.addWidget(self.nachrechnenknopf)
        ml.addWidget(leisten_feld)

        # Vergleichsleiste - nur sichtbar, solange A gemerkt ist
        self.vgl_leiste = QWidget(objectName="vergleichsleiste")
        self.vgl_leiste.setAttribute(Qt.WA_StyledBackground, True)
        vl = QHBoxLayout(self.vgl_leiste)
        vl.setContentsMargins(12, 6, 8, 6)
        vl.setSpacing(10)
        self.vgl_text = QLabel("", objectName="vergleichstext")
        self.vgl_text.setTextFormat(Qt.RichText)
        vl.addWidget(self.vgl_text, 1)
        self.vgl_modus = Segmente()
        self.vgl_modus.setzen([("neben", "Nebeneinander"), ("einzeln", "Einzeln (Leertaste)")],
                              self.einst.value("vergleich_modus", "neben"))
        self.vgl_modus.setToolTip("Taste V")
        self.vgl_modus.gewaehlt.connect(self._vergleich_modus)
        vl.addWidget(self.vgl_modus)
        self.vgl_weg = QPushButton("Vergleich beenden")
        self.vgl_weg.setCursor(Qt.PointingHandCursor)
        self.vgl_weg.setFocusPolicy(Qt.NoFocus)
        self.vgl_weg.setToolTip("Esc")
        self.vgl_weg.clicked.connect(self._vergleich_beenden)
        vl.addWidget(self.vgl_weg)
        self.vgl_leiste.hide()
        ml.addWidget(self.vgl_leiste)

        self.bildbereich = QWidget(objectName="transparent")
        bilder = QHBoxLayout(self.bildbereich)
        bilder.setContentsMargins(0, 0, 0, 0)
        bilder.setSpacing(10)
        self.bild_a = Bildflaeche()          # links: A (nur nebeneinander)
        self.bild = Bildflaeche()            # rechts bzw. allein: aktuelle Variante
        self.bild_a.hide()
        self.bild.blick.connect(lambda z, x, y: self.bild_a.set_blick(z, x, y))
        self.bild_a.blick.connect(lambda z, x, y: self.bild.set_blick(z, x, y))
        bilder.addWidget(self.bild_a, 1)
        bilder.addWidget(self.bild, 1)
        for b in (self.bild, self.bild_a):
            b.menue.connect(self._bildmenue)
        ml.addWidget(self.bildbereich, 1)
        self.tastenzeile = QLabel(objectName="leise")
        self.tastenzeile.setAlignment(Qt.AlignCenter)
        self.tastenzeile.setWordWrap(True)              # kleine Bildschirme: zwei Zeilen
        ml.addWidget(self.tastenzeile)
        teiler.addWidget(mitte)

        # rechts: Kennwerte
        rechts, rl = _panel()
        rechts.setMinimumWidth(270)
        rechts.setMaximumWidth(430)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        innen = QWidget(objectName="transparent")
        il = QVBoxLayout(innen)
        il.setContentsMargins(0, 0, 6, 0)
        il.setSpacing(10)
        self.kennung = QLabel("–", objectName="titel")
        self.kennzeile = QLabel("", objectName="gedaempft")
        self.kennzeile.setWordWrap(True)
        il.addWidget(self.kennung)
        il.addWidget(self.kennzeile)
        # Vergleich mit A (nur sichtbar, solange A gemerkt ist)
        self.vgl_kasten = QWidget(objectName="transparent")
        vk = QVBoxLayout(self.vgl_kasten)
        vk.setContentsMargins(0, 4, 0, 6)
        vk.setSpacing(6)
        vk.addWidget(QLabel("VERGLEICH MIT A", objectName="abschnitt"))
        self.tab_vgl = Tabelle(["", "A", "jetzt", "Δ"])
        vk.addWidget(self.tab_vgl)
        self.vgl_geo_titel = QLabel("GEOMETRIE: WAS IST ANDERS", objectName="abschnitt")
        vk.addWidget(self.vgl_geo_titel)
        self.tab_vgl_geo = Tabelle(["", "A", "jetzt", "Δ"])
        vk.addWidget(self.tab_vgl_geo)
        self.vgl_fuss = QLabel("", objectName="leise")
        self.vgl_fuss.setWordWrap(True)
        vk.addWidget(self.vgl_fuss)
        self.vgl_kasten.hide()
        il.addWidget(self.vgl_kasten)
        gitter = QGridLayout()
        gitter.setSpacing(10)
        self.kpi_abtrieb = Kpi("Abtrieb (nutzbar)")
        self.kpi_widerstand = Kpi("Widerstand Cd")
        self.kpi_gleitzahl = Kpi("Abtrieb / Widerstand")
        self.kpi_winkel = Kpi("Gewählter Winkel")
        for i, k in enumerate((self.kpi_abtrieb, self.kpi_widerstand, self.kpi_gleitzahl,
                               self.kpi_winkel)):
            gitter.addWidget(k, i // 2, i % 2)
        il.addLayout(gitter)
        self.rechnung_titel = QLabel("RECHNUNG", objectName="abschnitt")
        il.addWidget(self.rechnung_titel)
        self.tab_rechnung = Tabelle(["", "Wert"])
        self.tab_rechnung.horizontalHeader().setVisible(False)
        il.addWidget(self.tab_rechnung)
        bezug = QLabel("Ganzer Flügel, alle Elemente. Rückströmung = Anteil der gesamten "
                       "Profiloberfläche (Saug- und Druckseite), an dem die Wandschubspannung "
                       "nach vorn zeigt; einige Prozent kommen immer von den Nasen. "
                       "Wo genau: Tabelle „Je Element“ und Bildart Wand.", objectName="leise")
        bezug.setWordWrap(True)
        il.addWidget(bezug)
        # [V24] je Element aus der Wandtabelle (Wunsch Marco 20.11.2026)
        self.element_titel = QLabel("JE ELEMENT", objectName="abschnitt")
        il.addWidget(self.element_titel)
        self.tab_element = Tabelle(["Element", "y+ max", "Rückstr.", "Ablös. ab"])
        il.addWidget(self.tab_element)
        self.element_hinweis = QLabel("", objectName="leise")
        self.element_hinweis.setWordWrap(True)
        il.addWidget(self.element_hinweis)
        il.addWidget(QLabel("GEOMETRIE", objectName="abschnitt"))
        self.tab_geo = Tabelle(["Element", "Sehne", "Winkel", "Overlap", "Spalt"])
        il.addWidget(self.tab_geo)
        einheiten = QLabel("Längen in mm, Winkel in Grad. Spalt und Overlap zum Element davor.",
                           objectName="leise")
        einheiten.setWordWrap(True)
        il.addWidget(einheiten)
        il.addWidget(QLabel("ANSTELLWINKEL", objectName="abschnitt"))
        self.tab_winkel = Tabelle(["Winkel", "Abtrieb", "Cd", "Rückstr.", "Strömung"])
        il.addWidget(self.tab_winkel)
        il.addWidget(QLabel("HERKUNFT", objectName="abschnitt"))
        self.herkunft = QLabel("", objectName="gedaempft")
        self.herkunft.setWordWrap(True)
        self.herkunft.setTextFormat(Qt.RichText)
        il.addWidget(self.herkunft)
        il.addStretch(1)
        scroll.setWidget(innen)
        rl.addWidget(scroll)
        teiler.addWidget(rechts)
        teiler.setStretchFactor(0, 0)
        teiler.setStretchFactor(1, 1)
        teiler.setStretchFactor(2, 0)
        # Seitenspalten bekommen zuerst ihre Wunschbreite (wie bisher 290/380), auf
        # kleinen Bildschirmen werden sie bis zum Minimum schmaler; das Bild den Rest
        self._teiler_varianten = anpassung.SeitenTeiler(teiler, links=(210, 290), rechts=(330, 380),
                                                        mitte_min=360)
        return teiler

    def _tasten(self):
        self._ansicht_tasten = []

        def taste(k, fn):
            s = QShortcut(QKeySequence(k), self)
            s.setContext(Qt.ApplicationShortcut)
            s.activated.connect(fn)
            if k not in (Qt.Key_F1, Qt.Key_Escape):
                # im Reiter "Neuer Lauf" gehoeren die Tasten den Eingabefeldern
                self._ansicht_tasten.append(s)
        taste(Qt.Key_Right, lambda: self._schritt_variante(+1))
        taste(Qt.Key_Left, lambda: self._schritt_variante(-1))
        taste(Qt.Key_Down, lambda: self._schritt(self.bildart, +1))
        taste(Qt.Key_Up, lambda: self._schritt(self.bildart, -1))
        taste(Qt.Key_PageDown, lambda: self._schritt(self.genwahl, +1))
        taste(Qt.Key_PageUp, lambda: self._schritt(self.genwahl, -1))
        taste(Qt.Key_N, lambda: self._schritt(self.ansicht, +1, rund=True))
        taste(Qt.Key_W, lambda: self._schritt(self.winkelwahl, +1, rund=True))
        for i, k in enumerate((Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4, Qt.Key_5,
                               Qt.Key_6, Qt.Key_7, Qt.Key_8, Qt.Key_9)):
            taste(k, lambda i=i: self._winkel_nummer(i))
        taste(Qt.Key_A, self._vergleich_merken)
        taste(Qt.Key_Space, self._vergleich_umschalten)
        taste(Qt.Key_V, lambda: self._vergleich_modus(
            "einzeln" if self.vgl_modus.wert() == "neben" else "neben", setzen=True))
        taste(Qt.Key_0, lambda: self.bild.zurueck())
        taste(Qt.Key_F5, lambda: self._neu_laden(still=False))
        taste("Ctrl+C", self._ansicht_kopieren)
        taste("Ctrl+S", self._ansicht_speichern)
        taste(Qt.Key_T, lambda: self.thema("light" if F.dunkel else "dark"))
        taste(Qt.Key_F1, lambda: self.hilfe.umschalten())
        taste(Qt.Key_Question, lambda: self.hilfe.umschalten())
        taste(Qt.Key_Escape, self._escape)

    def _winkel_nummer(self, i: int):
        """Taste 1, 2, 3 ...: den i-ten Winkel (von links) waehlen, wenn es dort Bilder gibt."""
        knoepfe = self.winkelwahl._knoepfe
        if i < len(knoepfe) and knoepfe[i][1].isEnabled():
            self.winkelwahl.waehlen(knoepfe[i][0], melden=True)

    # -- Thema -------------------------------------------------------------
    def thema(self, name):
        global F
        F = theme.THEMES.get(str(name), theme.DUNKEL)
        QApplication.instance().setStyleSheet(theme.stylesheet(F))
        self.themenwahl.waehlen(F.name)
        self.einst.setValue("thema", F.name)
        datei = "dd_wortmarke_dunkel.png" if F.dunkel else "dd_wortmarke_hell.png"
        pm = QPixmap(str(ASSETS / datei))
        dpr = self.devicePixelRatioF()
        pm = pm.scaledToHeight(int(46 * dpr), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        self.wortmarke.setPixmap(pm)
        self.trenner.setStyleSheet(f"background: {F.linie_stark};")
        self.legende.setText(f'<span style="color:{F.gut}">●</span>&nbsp; erreicht das Ziel'
                             f'&nbsp;&nbsp;&nbsp;&nbsp;<span style="color:{F.schlecht}">●</span>'
                             f'&nbsp; unter dem Ziel')
        def k(t):
            return (f'<span style="background:{F.karte};border:1px solid {F.linie_stark};'
                    f'color:{F.text};">&nbsp;{t}&nbsp;</span>')
        self.tastenzeile.setText(
            f"{k('←')} {k('→')} Variante &nbsp;&nbsp;&nbsp; {k('↑')} {k('↓')} Bildart &nbsp;&nbsp;&nbsp; "
            f"{k('Bild ↑')} {k('Bild ↓')} Generation &nbsp;&nbsp;&nbsp; {k('N')} nah / Nachlauf "
            f"&nbsp;&nbsp;&nbsp; {k('A')} merken &nbsp; {k('V')} nebeneinander &nbsp;&nbsp;&nbsp; "
            f"{k('Mausrad')} Zoom &nbsp;&nbsp;&nbsp; {k('F1')} alle Tasten")
        _titelleiste_dunkel(self, F.dunkel)
        self.liste.viewport().update()
        if hasattr(self, "lauf_seite"):
            self.lauf_seite.thema()
        self.bild.update()
        self.bild_a.update()
        if self.variante:
            self._vergleich_anzeigen()
        self.verlauf.zeichnen(self.lauf, self.variante)
        for seite in (self.statistik, self.vergleich_seite, self.tabelle):
            seite.thema()

    # -- Laeufe ------------------------------------------------------------
    def _wurzeln(self) -> list[Path]:
        wurzeln = [WURZEL / "laeufe"]
        # Laeufe aus Phis Framework: dd_framework/02_Projekte/<Projekt>/<Datum>_Optimization
        wurzeln.append(WURZEL / "dd_framework" / "02_Projekte")
        # Die Ablage im SharePoint (per OneDrive synchronisiert). AeroTool_starten.bat
        # setzt FSE_STUDIEN aus _pfade.bat - so findet auch ein Rechner ohne eigene
        # Studie (nur zum Ansehen) alle abgelegten Laeufe.
        for teil in os.environ.get("FSE_STUDIEN", "").split(os.pathsep):
            if teil.strip():
                wurzeln.append(Path(teil.strip()))
        try:
            from .. import config as config_modul
            cfg = config_modul.load(WURZEL / "config" / "default.yaml"
                                    if (WURZEL / "config" / "default.yaml").exists() else None,
                                    root=WURZEL)
            ablage = cfg.get("starccm.ablage", "")
            if ablage:
                wurzeln.append(Path(str(ablage)))
        except Exception:
            pass
        eindeutig = []
        for w in wurzeln:
            try:
                w = w.resolve()
            except OSError:
                pass
            if w not in eindeutig:
                eindeutig.append(w)
        return eindeutig

    def _laeufe_suchen(self, start: Path | None):
        laeufe = daten.laeufe_finden(self._wurzeln())
        if start and Path(start) not in laeufe:
            laeufe.insert(0, Path(start))
        self.laufwahl.blockSignals(True)
        self.laufwahl.clear()
        for o in laeufe:
            ort = ("Ablage" if any(t in str(o) for t in ("03_Studien", "Speicher-DD23"))
                   else "lokal")
            name = f"{o.parent.name} / {_laufzeit(o.name)}" if daten.ist_dd_lauf(o) else o.name
            self.laufwahl.addItem(f"{name}   ·   {ort}", str(o))
        self.laufwahl.blockSignals(False)
        ziel = str(start) if start else self.einst.value("lauf", "")
        i = self.laufwahl.findData(ziel)
        self.laufwahl.setCurrentIndex(i if i >= 0 else 0)
        self._lauf_gewaehlt()

    def _ordner_oeffnen(self):
        o = QFileDialog.getExistingDirectory(self, "Laufordner wählen (mit lauf.json oder <Datum>_Optimization)",
                                             str(WURZEL / "laeufe"))
        if o:
            o = Path(o)
            # Projektordner aus Phis Framework gewaehlt: den neuesten Lauf darin nehmen
            if not (o / "lauf.json").exists() and not daten.ist_dd_lauf(o):
                try:
                    dd = sorted((u for u in o.iterdir() if daten.ist_dd_lauf(u)),
                                key=lambda u: u.stat().st_mtime)
                except OSError:
                    dd = []
                if dd:
                    o = dd[-1]
            self._laeufe_suchen(o)

    def _lauf_gewaehlt(self, *_):
        pfad = self.laufwahl.currentData()
        if not pfad:
            self.bild.zeigen(None, "", hinweis="Kein Lauf gefunden – oben „Ordner öffnen …“")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.lauf = daten.Lauf(Path(pfad))
        finally:
            QApplication.restoreOverrideCursor()
        self.einst.setValue("lauf", pfad)
        self._fp = daten.fingerabdruck(Path(pfad))
        # A bleibt gemerkt - so lassen sich auch Varianten aus zwei Studien vergleichen
        self.zeige_vergleich = False
        gens = self.lauf.generationen
        self.genwahl.setzen([(None, "Alle")] + [(g, f"G{g}") for g in gens],
                            gens[-1] if gens else None)
        n = len([v for v in self.lauf.varianten if v.gerechnet and not v.uebernommen_von])
        ziel = f"   ·   Ziel-Abtrieb {_zahl(self.lauf.ziel, 1)}" if self.lauf.ziel else ""
        self.status.setText(f"{len(gens)} Generationen   ·   {n} Varianten gerechnet{ziel}")
        self._liste_fuellen()
        if self.seiten.currentIndex() in (SEITE_STATISTIK, SEITE_VERGLEICH, SEITE_TABELLE):
            self._seite_fuellen(self.seiten.currentIndex())
        # Statistik schon vorbereiten, wenn man gerade nicht hinsieht (nach 1,5 s Ruhe)
        QTimer.singleShot(1500, lambda p=pfad: self._vorrechnen(p))

    def _vorrechnen(self, pfad):
        if pfad == self.laufwahl.currentData():
            self.auswerter.holen(Path(pfad), lambda _e, _f: None, getattr(self, "_fp", None))

    # -- Liste ---------------------------------------------------------------
    def _liste_fuellen(self):
        if not self.lauf:
            return
        alt = self.variante.kennung if self.variante else None
        vs = self.lauf.in_generation(self.genwahl.wert())
        if self.sortierung.wert() == "rang":
            vs = sorted(vs, key=lambda v: (v.platz is None, v.platz or 0, v.kennung))
        self.liste.blockSignals(True)
        self.liste.clear()
        wahl = 0
        for i, v in enumerate(vs):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, v)
            self.liste.addItem(it)
            if v.kennung == alt:
                wahl = i
        self.liste.blockSignals(False)
        if vs:
            self.liste.setCurrentRow(wahl)
            self._variante_gewaehlt(self.liste.currentItem())

    def _variante_gewaehlt(self, it, *_):
        if it is None:
            return
        self.variante = it.data(Qt.UserRole)
        self.zeige_vergleich = False
        self._vergleich_anzeigen()          # Bildarten, Bild, Kennwerte, Vergleichsleiste
        if self.seiten.currentIndex() == SEITE_VERLAUF:
            self.verlauf.zeichnen(self.lauf, self.variante)

    def _schritt_variante(self, d):
        if self.seiten.currentIndex() != SEITE_VARIANTEN or self.liste.count() == 0:
            return
        self.liste.setCurrentRow(max(0, min(self.liste.count() - 1, self.liste.currentRow() + d)))

    def _schritt(self, seg: Segmente, d, rund=False):
        werte = seg.werte()
        if not werte:
            return
        i = werte.index(seg.wert()) if seg.wert() in werte else 0
        j = (i + d) % len(werte) if rund else max(0, min(len(werte) - 1, i + d))
        if j != i:
            seg.waehlen(werte[j], melden=True)

    def _seite(self, n):
        self.seiten.setCurrentIndex(n)
        for s in getattr(self, "_ansicht_tasten", []):
            # Tasten der Bildansicht nur bei Varianten und Verlauf - sonst gehoeren
            # sie den Eingabefeldern und Tabellen
            s.setEnabled(n in (SEITE_VARIANTEN, SEITE_VERLAUF))
        for i, k in enumerate(self.reiter):
            k.setChecked(i == n)
        self._seite_fuellen(n)

    def _lauf_liste(self) -> list[tuple[str, str]]:
        return [(self.laufwahl.itemText(i).split("   ·   ")[0], self.laufwahl.itemData(i))
                for i in range(self.laufwahl.count())]

    def _seite_fuellen(self, n):
        """Die sichtbare Seite mit dem aktuellen Lauf fuellen (die Auswertungen
        laufen im Hintergrund und sind zwischengespeichert)."""
        pfad = self.laufwahl.currentData()
        fp = getattr(self, "_fp", None)
        if n == SEITE_VERLAUF:
            self.verlauf.zeichnen(self.lauf, self.variante)
        elif n == SEITE_STATISTIK:
            self.statistik.zeigen(Path(pfad) if pfad else None, fp)
        elif n == SEITE_VERGLEICH:
            self.vergleich_seite.aktualisieren(self._lauf_liste(), pfad)
        elif n == SEITE_TABELLE:
            self.tabelle.zeigen(Path(pfad) if pfad else None, [p for _n, p in self._lauf_liste()], fp)
        elif n == SEITE_NEU:
            self.lauf_seite.aktualisieren()

    def _kennung_waehlen(self, kennung: str, oeffnen: bool):
        """Klick in der Statistik (Pareto): Variante waehlen, Doppelklick zeigt sie."""
        v = next((x for x in (self.lauf.varianten if self.lauf else []) if x.kennung == kennung), None)
        if v is None:
            return
        self._aus_verlauf(v, oeffnen)

    def _aus_tabelle(self, ordner: str, kennung: str):
        """Doppelklick in der Ergebnistabelle: Lauf und Variante zeigen."""
        if ordner and ordner != self.laufwahl.currentData():
            i = self.laufwahl.findData(ordner)
            if i >= 0:
                self.laufwahl.setCurrentIndex(i)
        self._kennung_waehlen(kennung, True)

    def _aus_verlauf(self, v, oeffnen: bool):
        """Klick im Reiter Verlauf: Variante waehlen (Doppelklick: auch zeigen)."""
        if self.genwahl.wert() is not None and self.genwahl.wert() != v.generation:
            self.genwahl.waehlen(v.generation, melden=True)
        for i in range(self.liste.count()):
            if self.liste.item(i).data(Qt.UserRole) is v:
                self.liste.setCurrentRow(i)
                break
        self.status.setText(f"{v.kennung} gewählt" + ("" if oeffnen else
                            " – Doppelklick zeigt die Bilder"))
        if oeffnen:
            self._seite(SEITE_VARIANTEN)

    def _neu_laden(self, still=True):
        """Lauf neu einlesen, Auswahl (Generation, Variante, A, Bildart, Zoom)
        behalten. still=True: nur wenn sich etwas geaendert hat (Uhr)."""
        pfad = self.laufwahl.currentData()
        if not pfad or self.isMinimized():
            return
        fp = daten.fingerabdruck(Path(pfad))
        if still and fp == getattr(self, "_fp", None):
            return
        vorher = {v.kennung for v in self.lauf.varianten if v.gerechnet} if self.lauf else set()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lauf = daten.Lauf(Path(pfad))
        finally:
            QApplication.restoreOverrideCursor()
        self.lauf, self._fp = lauf, fp
        self._bilderlisten.clear()               # neue Bilder koennen dazugekommen sein
        if self.vergleich:                       # A aus diesem Lauf: frisch einlesen
            frisch = next((v for v in lauf.varianten if v.ordner == self.vergleich.ordner), None)
            if frisch is not None:
                self.vergleich = frisch
        gens = lauf.generationen
        alt_g = self.genwahl.wert()
        letzte_alt = self.genwahl.werte()[-1] if self.genwahl.werte() else None
        # Stand man auf der neuesten Generation, geht es mit der neuen weiter
        neu_g = gens[-1] if (alt_g == letzte_alt and gens) else (alt_g if alt_g in gens else None)
        self.genwahl.setzen([(None, "Alle")] + [(g, f"G{g}") for g in gens], neu_g)
        self._liste_fuellen()
        if self.seiten.currentIndex() in (SEITE_VERLAUF, SEITE_STATISTIK, SEITE_VERGLEICH, SEITE_TABELLE):
            self._seite_fuellen(self.seiten.currentIndex())
        neu = len({v.kennung for v in lauf.varianten if v.gerechnet} - vorher)
        n = len([v for v in lauf.varianten if v.gerechnet and not v.uebernommen_von])
        from datetime import datetime
        self.status.setText(f"Neu geladen {datetime.now():%H:%M}   ·   {len(gens)} Generationen   ·   "
                            f"{n} Varianten gerechnet" + (f"   ·   {neu} neu" if neu else ""))

    def _uhr_tick(self):
        """Alle 20 s: Fingerabdruck im Hintergrund pruefen (bei OneDrive kann das
        dauern) und nur bei einer Aenderung neu laden - das Fenster ruckelt nicht."""
        pfad = self.laufwahl.currentData()
        if not pfad or self.isMinimized():
            return
        self.auswerter.hg.starten(("fingerabdruck", pfad), lambda: daten.fingerabdruck(Path(pfad)),
                                  lambda fp, _f, p=pfad: self._fp_da(p, fp))

    def _fp_da(self, pfad, fp):
        if fp is not None and pfad == self.laufwahl.currentData() and fp != getattr(self, "_fp", None):
            self._neu_laden(still=False)

    def _lauf_ansehen(self, pfad):
        self._laeufe_suchen(Path(pfad))
        self._seite(0)

    # -- Bilder ----------------------------------------------------------------
    def _bildarten_setzen(self):
        v = self.variante
        bilder = self._bilderliste(v) if v else []
        self._bilder = bilder
        da = {b.groesse for b in bilder}
        arten = [g for g in daten.BILDGROESSEN if g in da] or daten.BILDGROESSEN[:1]
        if self._profile_moeglich():
            arten.append("Profile")
        alt = self.bildart.wert()
        self.bildart.setzen([(a, "Profile übereinander" if a == "Profile" else a) for a in arten],
                            alt if alt in arten else arten[0])
        self._ansichten_setzen()

    def _bilderliste(self, v: daten.Variante) -> list:
        """Bilder einer Variante (gemerkt - im SharePoint dauert das Suchen)."""
        schl = str(v.ordner)
        if schl not in self._bilderlisten:
            self._bilderlisten[schl] = v.bilder()
            while len(self._bilderlisten) > 60:
                self._bilderlisten.pop(next(iter(self._bilderlisten)))
        return self._bilderlisten[schl]

    def _ansichten_setzen(self):
        art = self.bildart.wert()
        bilder = [b for b in getattr(self, "_bilder", []) if b.groesse == art]
        if art == "Profile":
            eintraege = [("baulage", "Baulage")]
        elif art == "Wand":
            eintraege = [("uebersicht", "y+ und Ablösung")]
        elif art == "Cp-Verlauf":
            eintraege = [("nah", "Cp über x")]
        elif art == "Netzdetails":
            reihenfolge = [n for n in daten.NETZDETAILS if any(b.ansicht == n for b in bilder)]
            namen = {n: n.replace("netz_", "").replace("_nah", " nah").replace("_", " ").title()
                     for n in reihenfolge}
            eintraege = [(n, namen[n]) for n in reihenfolge] or [("netz_gesamt", "Gesamt")]
        else:
            eintraege = [(a, t) for a, t in (("nah", "Nah"), ("nachlauf", "Nachlauf"))
                         if any(b.ansicht == a for b in bilder)] or [("nah", "Nah")]
        alt = self.ansicht.wert()
        self.ansicht.setzen(eintraege, alt if alt in [e[0] for e in eintraege] else eintraege[0][0])
        winkel = [z.get("winkel_grad") for z in (self.variante.winkel if self.variante else [])]
        winkel = [w for w in winkel if isinstance(w, float)] or [0.0]
        da = {b.winkel for b in bilder}
        schluessel = []
        for k, w in enumerate(winkel, start=1):
            s = daten.winkel_schluessel(w)
            if s not in da and f"AOA_{k:02d}" in da:      # alte Ketten-Bilder (vor V21)
                s = f"AOA_{k:02d}"
            schluessel.append((s, f"{w:+g}°".replace("+0°", "0°"), s))
        gesperrt = [s for s, _, _ in schluessel if s not in da]
        alt_w = self.winkelwahl.wert()
        frei = [s for s, _, _ in schluessel if s not in gesperrt]
        # Den Winkel, den du zuletzt selbst gewaehlt hast, behalten - auch wenn
        # zwischendurch Netzdetails (gilt fuer alle Winkel) zu sehen waren.
        wahl = (self._winkel_wunsch if self._winkel_wunsch in frei
                else alt_w if alt_w in frei else (frei[0] if frei else None))
        self.winkelwahl.setzen([(s, t) for s, t, _ in schluessel], wahl, gesperrt=gesperrt)
        self.winkelwahl.setToolTip("Für diesen Winkel gibt es kein Bild – Bilder je Winkel gibt es "
                                   "erst ab Makro V21 (17.11.2026)." if gesperrt else "")
        # Netzdetails und Residuen gelten fuer alle Winkel gemeinsam: Winkelwahl ausblenden,
        # sonst wird die Leiste mit den sieben Netz-Ausschnitten breiter als ein Full-HD-Bildschirm.
        self.winkelwahl.setVisible(art not in ("Netzdetails", "Residuen", "Profile"))
        # Zoom zuruecksetzen, wenn ein anderer Bildausschnitt kommt (nah/Nachlauf,
        # anderes Netzdetail); beim Blaettern durch Varianten bleibt er stehen.
        schl = (art if art in ("Netzdetails", "Residuen", "Profile", "Wand") else "feld",
                self.ansicht.wert())
        if schl != self._blick_schluessel:
            self._blick_schluessel = schl
            self.bild.zurueck(melden=False)
            self.bild_a.zurueck(melden=False)
        self._bild_zeigen()

    def _winkel_gewaehlt(self, s):
        self._winkel_wunsch = s
        self._bild_zeigen()

    def _bild_laden(self, pfad: Path) -> QImage | None:
        schl = str(pfad)
        if schl in self._cache:
            self._cache.move_to_end(schl)
            return self._cache[schl]
        if schl in self._im_flug:
            # wird gerade im Hintergrund gelesen: darauf warten statt doppelt lesen
            from PySide6.QtCore import QEventLoop
            import time as _t
            ende = _t.perf_counter() + 1.0
            while schl in self._im_flug and _t.perf_counter() < ende:
                QApplication.processEvents(QEventLoop.ExcludeUserInputEvents, 5)
                self._vorlade_pool.waitForDone(5)
            if schl in self._cache:
                self._cache.move_to_end(schl)
                return self._cache[schl]
        bild = _bild_lesen(schl)
        if bild is None:
            return None
        self._cache[schl] = bild
        while len(self._cache) > 30:
            self._cache.popitem(last=False)
        return bild

    # -- Vergleich ------------------------------------------------------------
    def _hat_vergleich(self) -> bool:
        """A gemerkt und nicht dieselbe Variante wie die aktuelle."""
        return bool(self.vergleich and self.variante
                    and self.vergleich.ordner != self.variante.ordner)

    def _nebeneinander(self) -> bool:
        return self._hat_vergleich() and self.vgl_modus.wert() == "neben"

    def _profile_moeglich(self) -> bool:
        return (self._hat_vergleich() and daten.profil(self.vergleich) is not None
                and daten.profil(self.variante) is not None)

    def _treffer(self, v: daten.Variante):
        """(alle Bilder, passende Bildart/Ansicht, passend auch im Winkel) fuer v."""
        art, ansicht, winkel = self.bildart.wert(), self.ansicht.wert(), self.winkelwahl.wert()
        bilder = self._bilderliste(v)
        null = daten.winkel_schluessel(0.0)
        passend = [b for b in bilder if b.groesse == art and b.ansicht == ansicht]
        if art in ("Netzdetails", "Residuen"):
            treffer = passend                      # ein Bild fuer alle Winkel
        else:
            treffer = [b for b in passend if b.winkel == (winkel or null)]
        if art == "Cp-Verlauf":
            # 25.11.2026: lieber aus der Wandtabelle zeichnen (Vektorgrafik, scharf beim
            # Hineinzoomen) als das fertige PNG der Werkstatt laden
            treffer.sort(key=lambda b: b.pfad.suffix.lower() != ".csv")
        return bilder, passend, treffer

    # -- Vorladen (22.11.2026): die Nachbarn in der Liste schon im Hintergrund
    # lesen, damit der Wechsel mit den Pfeiltasten ohne Warten geht.
    def _vorladen(self):
        if self.seiten.currentIndex() != SEITE_VARIANTEN or self.liste.count() < 2:
            return
        art = self.bildart.wert()
        if art in ("Wand", "Cp-Verlauf", "Profile"):
            return
        zeile = self.liste.currentRow()
        for d in (1, -1, 2):
            i = zeile + d
            if not 0 <= i < self.liste.count():
                continue
            v = self.liste.item(i).data(Qt.UserRole)
            _b, _p, treffer = self._treffer(v)
            if not treffer:
                continue
            schl = str(treffer[0].pfad)
            if schl in self._cache or schl in self._im_flug:
                continue
            self._im_flug.add(schl)
            self._vorlade_pool.start(_BildLeser(self._vorlade_bote, schl))

    def _vorgeladen(self, schl: str, bild):
        self._im_flug.discard(schl)
        if bild is None or bild.isNull() or schl in self._cache:
            return
        self._cache[schl] = bild
        while len(self._cache) > 30:
            self._cache.popitem(last=False)

    def _bild_von(self, v: daten.Variante):
        """(Bild, Beschriftung, Hinweis) fuer Variante v bei der aktuellen Wahl."""
        art, ansicht, winkel = self.bildart.wert(), self.ansicht.wert(), self.winkelwahl.wert()
        bilder, passend, treffer = self._treffer(v)
        if art == "Wand" and treffer:
            bild = self._wand_bild(treffer[0].pfad, v)
        elif art == "Cp-Verlauf" and treffer and treffer[0].pfad.suffix.lower() == ".csv":
            bild = self._cp_bild(treffer[0].pfad, v, w_titel=winkel)
        else:
            bild = self._bild_laden(treffer[0].pfad) if treffer else None
        self._letzte_quelle = treffer[0].pfad if treffer else None
        w_text = "0°"
        for t in self.winkelwahl._knoepfe:
            if t[0] == winkel:
                w_text = t[1].text()
        ansicht_text = {"nah": "nah", "nachlauf": "Nachlauf"}.get(ansicht)
        if ansicht_text is None:
            ansicht_text = next((k.text() for s_, k in self.ansicht._knoepfe if s_ == ansicht),
                                str(ansicht))
        teile = [v.kennung, art]
        if self.winkelwahl.isVisible():
            teile.append(w_text)
        teile.append(ansicht_text)
        if not bilder:
            hinweis = "Für diese Variante gibt es keine Bilder\n(nicht gerechnet oder noch in der Ablage)"
        elif passend and not treffer:
            hinweis = f"{v.kennung} hat kein {art}-Bild bei {w_text}"
        else:
            hinweis = f"{v.kennung} hat kein Bild „{art} · {ansicht_text}“"
        return bild, "   ·   ".join(teile), hinweis

    def _bild_zeigen(self):
        if not self.variante:
            return
        art = self.bildart.wert()
        if art == "Profile":
            # volle Breite: Wenn gerade noch zwei Bilder nebeneinander standen,
            # ist self.bild erst halb so breit - die Grafik soll aber die ganze Flaeche nutzen
            breite = self.bild.width() + (self.bild_a.width() + 10 if self.bild_a.isVisible() else 0)
            self.bild_a.hide()
            bild = self._profile_bild(breite) if self._profile_moeglich() else None
            self.bild.quelle, self.bild.variante = None, self.variante
            self.bild.zeigen(bild, f"{self.vergleich.kennung} und {self.variante.kennung}   ·   "
                                   "Profile in Baulage" if bild else "",
                             hinweis="Für A oder die aktuelle Variante fehlt erbgut.json "
                                     "oder der Aufbau des Laufs")
            return
        if self._nebeneinander():
            self.bild_a.show()
            bild, text, hinweis = self._bild_von(self.vergleich)
            self.bild_a.zeigen(bild, text, "A", hinweis, marke_farbe=F.marke)
            self.bild_a.quelle, self.bild_a.variante = self._letzte_quelle, self.vergleich
            bild, text, hinweis = self._bild_von(self.variante)
            self.bild.zeigen(bild, text, "jetzt", hinweis)
            self.bild.quelle, self.bild.variante = self._letzte_quelle, self.variante
            return
        self.bild_a.hide()
        zeige_a = self.zeige_vergleich and self._hat_vergleich()
        v = self.vergleich if zeige_a else self.variante
        bild, text, hinweis = self._bild_von(v)
        self.bild.quelle, self.bild.variante = self._letzte_quelle, v
        if zeige_a:
            marke, farbe = "A  ·  Leertaste: zurück", F.marke
        elif self._hat_vergleich():
            marke, farbe = "jetzt  ·  Leertaste: A", None
        else:
            marke, farbe = (f"Platz {v.platz}" if v.platz == 1 else ""), None
        self.bild.zeigen(bild, text, marke, hinweis, marke_farbe=farbe)
        QTimer.singleShot(0, self._vorladen)

    def _profile_bild(self, breite: int) -> QImage | None:
        """A und die aktuelle Variante als Umrisse uebereinander (matplotlib)."""
        schl = ("profile", str(self.vergleich.ordner), str(self.variante.ordner), F.name,
                breite // 50, self.bild.height() // 50)
        if schl in self._cache:
            return self._cache[schl]
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        b, h = max(breite, 400), max(self.bild.height(), 300)
        fig = Figure(figsize=(b / 100, h / 100), dpi=200)
        FigureCanvasAgg(fig)
        fig.patch.set_facecolor(F.bildgrund)
        ax = fig.add_axes([0.06, 0.09, 0.91, 0.82])
        ax.set_facecolor(F.bildgrund)
        for (v, farbe, name) in ((self.vergleich, F.marke, "A"), (self.variante, F.akzent, "jetzt")):
            for i, c in enumerate(daten.profil(v)):
                ax.fill(c[:, 0], c[:, 1], color=farbe, alpha=0.22, linewidth=0)
                ax.plot(c[:, 0], c[:, 1], color=farbe, linewidth=1.3,
                        label=f"{name}: {v.kennung}" if i == 0 else None)
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(True, color=F.linie, linewidth=0.5)
        ax.tick_params(colors=F.text_3, labelsize=6)
        for sp in ax.spines.values():
            sp.set_color(F.linie)
        ax.set_xlabel("x in mm (Nase des vordersten Elements bei 0)", color=F.text_3, fontsize=6)
        leg = ax.legend(loc="upper right", fontsize=7, frameon=False)
        for t in leg.get_texts():
            t.set_color(F.text)
        fig.canvas.draw()
        puffer = fig.canvas.buffer_rgba()
        bild = QImage(bytes(puffer), int(fig.bbox.width), int(fig.bbox.height),
                      QImage.Format_RGBA8888).copy()
        _vektor_anhaengen(bild, fig)          # scharf beim Hineinzoomen (25.11.2026)
        self._cache[schl] = bild
        return bild

    def _cp_bild(self, pfad: Path, v: daten.Variante, w_titel=None) -> QImage | None:
        """Druckverlauf (Cp über x je Element) aus der Wandtabelle zeichnen - für
        V24-Rechnungen, die noch kein fertiges Cp-Bild haben (fse_aero.wand.cp_figur)."""
        breite = max(self.bild.width(), 400)
        hoehe = max(self.bild.height(), 300)
        schl = ("cp", str(pfad), F.name, breite // 50, hoehe // 50)
        if schl in self._cache:
            return self._cache[schl]
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from .. import wand as wand_modul
        try:
            w = wand_modul.auswerten(pfad, namen=[e.name for e in v.elemente] or None)
        except Exception as fehler:          # noqa: BLE001 - Bild statt Absturz
            self.status.setText(f"Wandwerte nicht lesbar: {fehler}")
            return None
        fig = Figure(figsize=(breite / 100, hoehe / 100), dpi=200)
        FigureCanvasAgg(fig)
        farben = {"grund": F.bildgrund, "text": F.text, "text_3": F.text_3, "linie": F.linie,
                  "elemente": [F.akzent, F.marke, F.gut, F.text_2, F.warnung], "rueck": F.schlecht}
        titel = f"{v.kennung} · Druckverlauf" + (f" bei {w_titel}°" if w_titel else "")
        try:
            wand_modul.cp_figur(w, fig, farben=farben, titel=titel)
            fig.canvas.draw()
        except Exception as fehler:          # noqa: BLE001
            self.status.setText(f"Cp-Bild nicht zeichenbar: {fehler}")
            return None
        puffer = fig.canvas.buffer_rgba()
        bild = QImage(bytes(puffer), int(fig.bbox.width), int(fig.bbox.height),
                      QImage.Format_RGBA8888).copy()
        _vektor_anhaengen(bild, fig)          # scharf beim Hineinzoomen (25.11.2026)
        self._cache[schl] = bild
        return bild

    def _wand_bild(self, pfad: Path, v: daten.Variante) -> QImage | None:
        """[V24] y+ und Ablösung aus der Wandtabelle zeichnen (fse_aero.wand).
        Links der Flügel, eingefärbt nach y+ bzw. Strömungsrichtung an der Wand;
        rechts dieselben Werte über x/c je Element."""
        breite = max(self.bild.width(), 400)
        hoehe = max(self.bild.height(), 300)
        schl = ("wand", str(pfad), F.name, breite // 50, hoehe // 50)
        if schl in self._cache:
            return self._cache[schl]
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.colors import LogNorm
        from matplotlib.figure import Figure
        from .. import wand as wand_modul
        try:
            w = wand_modul.auswerten(pfad, namen=[e.name for e in v.elemente] or None)
        except Exception as fehler:          # noqa: BLE001 - Bild statt Absturz
            self.status.setText(f"Wandwerte nicht lesbar: {fehler}")
            return None
        fig = Figure(figsize=(breite / 100, hoehe / 100), dpi=200)
        FigureCanvasAgg(fig)
        fig.patch.set_facecolor(F.bildgrund)
        raster = fig.add_gridspec(2, 2, width_ratios=[1.25, 1], left=0.05, right=0.97,
                                  top=0.82, bottom=0.09, hspace=0.42, wspace=0.18)
        farben = [F.akzent, F.marke, F.gut, F.schlecht, F.text_2]

        def achse(a, titel):
            a.set_facecolor(F.bildgrund)
            a.set_title(titel, color=F.text, fontsize=6, loc="left")
            a.tick_params(colors=F.text_3, labelsize=5)
            for sp in a.spines.values():
                sp.set_color(F.linie)
            a.grid(True, color=F.linie, linewidth=0.4)

        # oben links: Flügel nach y+
        a1 = fig.add_subplot(raster[0, 0])
        achse(a1, "y+ an der Wand (Kreuz = höchstes y+)")
        sc = a1.scatter(w.x_mm, w.y_mm, c=np.clip(w.yplus, 0.05, None), s=2, cmap="turbo",
                        norm=LogNorm(vmin=0.1, vmax=30), linewidths=0)
        a1.plot(*w.yplus_max_ort_mm, marker="x", color=F.text, markersize=6, mew=1.2)
        a1.set_aspect("equal", adjustable="datalim")
        leiste = fig.colorbar(sc, ax=a1, fraction=0.04, pad=0.01)
        leiste.ax.tick_params(colors=F.text_3, labelsize=5)
        # unten links: Strömungsrichtung an der Wand (Saugseite)
        a3 = fig.add_subplot(raster[1, 0])
        achse(a3, "Saugseite: grün = liegt an, rot = Rückströmung")
        for e in w.elemente:
            im = w.gruppe == e.nummer
            xs, ys = w.x_mm[im], w.y_mm[im]
            a3.scatter(xs[~e.saug], ys[~e.saug], s=1, color=F.text_3, linewidths=0)
            an = e.saug & (e.tau_sehne >= 0)
            zu = e.saug & (e.tau_sehne < 0)
            a3.scatter(xs[an], ys[an], s=2, color=F.gut, linewidths=0)
            a3.scatter(xs[zu], ys[zu], s=3, color=F.schlecht, linewidths=0)
        a3.set_aspect("equal", adjustable="datalim")
        a3.set_xlabel("x in mm", color=F.text_3, fontsize=5)
        # rechts: über x/c je Element
        a2 = fig.add_subplot(raster[0, 1])
        achse(a2, "y+ über x/c (Saugseite durchgezogen)")
        a4 = fig.add_subplot(raster[1, 1], sharex=a2)
        achse(a4, "Wandschubspannung entlang der Sehne, Saugseite [Pa]")
        for e in w.elemente:
            f = farben[(e.nummer - 1) % len(farben)]
            for seite, stil in ((e.saug, "-"), (~e.saug, ":")):
                reihe = np.argsort(e.xc[seite])
                a2.plot(e.xc[seite][reihe], e.yplus[seite][reihe], stil, color=f, linewidth=0.8,
                        label=e.name if stil == "-" else None)
            reihe = np.argsort(e.xc[e.saug])
            a4.plot(e.xc[e.saug][reihe], e.tau_sehne[e.saug][reihe], color=f, linewidth=0.8,
                    label=e.name + (f" – Ablösung ab x/c {e.abloesung_ab_xc:.2f}".replace(".", ",")
                                    if e.abloesung_ab_xc is not None else ""))
        a2.axhline(1.0, color=F.text_3, linewidth=0.6, linestyle="--")
        a2.set_yscale("log")
        a4.axhline(0.0, color=F.text_3, linewidth=0.6)
        a4.set_xlabel("x/c (0 = Nase, 1 = Hinterkante)", color=F.text_3, fontsize=5)
        for a in (a2, a4):
            leg = a.legend(fontsize=5, frameon=False, loc="best")
            for t in leg.get_texts():
                t.set_color(F.text)
        fig.suptitle(w.zusammenfassung(), color=F.text, fontsize=6.5, x=0.05, ha="left", y=0.905)
        try:
            fig.canvas.draw()
        except Exception as fehler:          # noqa: BLE001
            self.status.setText(f"Wandbild nicht zeichenbar: {fehler}")
            return None
        puffer = fig.canvas.buffer_rgba()
        bild = QImage(bytes(puffer), int(fig.bbox.width), int(fig.bbox.height),
                      QImage.Format_RGBA8888).copy()
        _vektor_anhaengen(bild, fig)          # scharf beim Hineinzoomen (25.11.2026)
        self._cache[schl] = bild
        return bild

    def _vergleich_merken(self):
        if not self.variante:
            return
        self.vergleich = self.variante
        self.vergleich_lauf = self.lauf.name if self.lauf else ""
        self.zeige_vergleich = False
        self.status.setText(f"{self.variante.kennung} ist jetzt A – mit den Pfeiltasten zu "
                            "einer anderen Variante gehen")
        self._vergleich_anzeigen()

    def _vergleich_beenden(self):
        self.vergleich = None
        self.vergleich_lauf = ""
        self.zeige_vergleich = False
        self._vergleich_anzeigen()

    def _vergleich_modus(self, modus, setzen=False):
        if setzen:
            if not self._hat_vergleich():
                return
            self.vgl_modus.waehlen(modus)
        self.einst.setValue("vergleich_modus", modus)
        self.zeige_vergleich = False
        self._bild_zeigen()
        self._details()

    def _vergleich_umschalten(self):
        if self.seiten.currentIndex() != SEITE_VARIANTEN or not self._hat_vergleich():
            return
        if self.vgl_modus.wert() == "neben":
            # Leertaste im Nebeneinander-Modus: auf "einzeln" gehen und A zeigen
            self.vgl_modus.waehlen("einzeln")
            self.einst.setValue("vergleich_modus", "einzeln")
            self.zeige_vergleich = True
        else:
            self.zeige_vergleich = not self.zeige_vergleich
        self._bild_zeigen()
        self._details()

    # -- Bild kopieren / speichern / Ordner (Wunsch Marco 19.11.2026) ----------
    def _ansicht_pixmap(self) -> QPixmap:
        """Genau das, was man sieht: ein Bild oder beide nebeneinander, mit Zoom
        und Beschriftung."""
        return self.bildbereich.grab()

    def _dateiname(self) -> str:
        teile = []
        if self._nebeneinander():
            teile.append(f"A_{self.vergleich.kennung}_vs_{self.variante.kennung}")
        elif self.bild.variante is not None:
            teile.append(self.bild.variante.kennung)
        art = self.bildart.wert() or "Bild"
        teile.append(str(art))
        if self.winkelwahl.isVisible() and self.winkelwahl.wert():
            teile.append(f"{self.winkelwahl.wert()}grad")
        if art not in ("Profile",):
            teile.append(str(self.ansicht.wert()))
        name = "_".join(teile)
        return "".join(c if c.isalnum() or c in "-_+." else "_" for c in name) + ".png"

    def _ansicht_kopieren(self):
        if self.seiten.currentIndex() != SEITE_VARIANTEN or not self.variante:
            return
        QApplication.clipboard().setPixmap(self._ansicht_pixmap())
        self.status.setText("Bild kopiert – mit Strg+V in Word, PowerPoint oder Slack einfügen")

    def _ansicht_speichern(self):
        if self.seiten.currentIndex() != SEITE_VARIANTEN or not self.variante:
            return
        ordner = self.einst.value("speicherordner", "") or QStandardPaths.writableLocation(
            QStandardPaths.PicturesLocation)
        ziel, _ = QFileDialog.getSaveFileName(self, "Bild speichern",
                                              str(Path(ordner) / self._dateiname()),
                                              "PNG-Bild (*.png)")
        if not ziel:
            return
        if not ziel.lower().endswith(".png"):
            ziel += ".png"
        if self._ansicht_pixmap().save(ziel, "PNG"):
            self.einst.setValue("speicherordner", str(Path(ziel).parent))
            self.status.setText(f"Gespeichert: {Path(ziel).name}")
        else:
            self.status.setText("Speichern ging nicht – Ordner schreibgeschützt?")

    def _vektor_speichern(self, flaeche):
        daten_svg = getattr(flaeche._bild, "vektor_daten", None)
        if not daten_svg:
            return
        ordner = self.einst.value("speicherordner", "") or QStandardPaths.writableLocation(
            QStandardPaths.PicturesLocation)
        ziel, _ = QFileDialog.getSaveFileName(self, "Als Vektorgrafik speichern",
                                              str(Path(ordner) / self._dateiname()[:-4]) + ".svg",
                                              "SVG-Grafik (*.svg)")
        if not ziel:
            return
        if not ziel.lower().endswith(".svg"):
            ziel += ".svg"
        try:
            Path(ziel).write_bytes(daten_svg)
        except OSError:
            self.status.setText("Speichern ging nicht – Ordner schreibgeschützt?")
            return
        self.einst.setValue("speicherordner", str(Path(ziel).parent))
        self.status.setText(f"Gespeichert: {Path(ziel).name} (Vektorgrafik, beliebig vergrößerbar)")

    def _bildmenue(self, flaeche, pos):
        if not self.variante:
            return
        m = QMenu(self)
        m.addAction("Ansicht kopieren\tStrg+C", self._ansicht_kopieren)
        m.addAction("Ansicht speichern …\tStrg+S", self._ansicht_speichern)
        m.addSeparator()
        q = flaeche.quelle
        a = m.addAction("Originalbild kopieren (volle Auflösung)",
                        lambda: self._original_kopieren(q))
        a.setEnabled(bool(q))
        a = m.addAction("Originalbild öffnen",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(q))))
        a.setEnabled(bool(q))
        if getattr(flaeche._bild, "vektor_daten", None):
            m.addAction("Als Vektorgrafik speichern (SVG, für Doku/Plakat) …",
                        lambda: self._vektor_speichern(flaeche))
        v = flaeche.variante
        if v is not None:
            m.addAction(f"Ordner von {v.kennung} öffnen",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(v.ordner))))
            m.addAction(f"{v.kennung} nachrechnen (.sim aufheben) …", lambda: self._nachrechnen(v))
        if flaeche._zoom > 1.001:
            m.addSeparator()
            m.addAction("Ganzes Bild\t0", flaeche.zurueck)
        m.exec(pos)

    def _nachrechnen(self, v):
        """[22.11.2026] Variante noch einmal rechnen, fall.sim aufheben
        (python -m fse_aero.cli nachrechnen) - in einem eigenen Fenster."""
        if v is None:
            return
        from .. import nachrechnen
        if not any(d.name == "geometrie.step" for d in nachrechnen.eingaben_finden(v.ordner)):
            self.status.setText(f"{v.kennung}: keine geometrie.step im Ordner – nicht nachrechenbar")
            return
        frage = QMessageBox(self)
        frage.setWindowTitle("Variante nachrechnen")
        frage.setText(f"{v.kennung} noch einmal mit Star-CCM+ rechnen und die Simulation aufheben?")
        frage.setInformativeText(
            "Es rechnet so lange wie im Lauf (etwa 30–40 min auf 4 Kernen) und braucht eine Lizenz. "
            "Rechnet auf diesem Rechner gerade ein Lauf, wartet es auf eine freie Lizenz.\n\n"
            f"Ergebnis: {nachrechnen.standard_ziel()}\\…\\fall.sim")
        frage.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        frage.button(QMessageBox.Ok).setText("Rechnen")
        frage.button(QMessageBox.Cancel).setText("Abbrechen")
        if frage.exec() != QMessageBox.Ok:
            return
        python = Path(sys.executable)
        if python.name.lower().startswith("pythonw"):
            python = python.with_name(python.name.lower().replace("pythonw", "python"))
        aufruf = [str(python), "-m", "fse_aero.cli", "nachrechnen", str(v.ordner), "--warten"]
        try:
            extra = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if os.name == "nt" else {}
            subprocess.Popen(aufruf, cwd=str(WURZEL), **extra)
            self.status.setText(f"{v.kennung}: Nachrechnen gestartet – eigenes Fenster")
        except OSError as fehler:
            self.status.setText(f"Nachrechnen ging nicht: {fehler}")

    def _original_kopieren(self, pfad):
        bild = QImage(str(pfad)) if pfad else QImage()
        if not bild.isNull():
            QApplication.clipboard().setImage(bild)
            self.status.setText(f"Originalbild kopiert ({bild.width()} × {bild.height()})")

    def _escape(self):
        if self.hilfe.isVisible():
            self.hilfe.hide()
        elif self.vergleich and self.seiten.currentIndex() == SEITE_VARIANTEN:
            self._vergleich_beenden()

    def _vergleich_anzeigen(self):
        """Leiste, Knopf, Bildarten und Kennwerte nach einer Aenderung an A."""
        a = self.vergleich
        if a:
            fremd = bool(self.lauf and self.vergleich_lauf and self.vergleich_lauf != self.lauf.name)
            herkunft = (f'&nbsp;&nbsp;<span style="color:{F.text_3}">aus {self.vergleich_lauf}</span>'
                        if fremd else "")
            if self._hat_vergleich():
                jetzt = f'&nbsp;&nbsp;↔&nbsp;&nbsp;<b>jetzt: {self.variante.kennung}</b>'
            else:
                jetzt = (f'&nbsp;&nbsp;<span style="color:{F.text_3}">– jetzt mit ← → zu einer '
                         f'anderen Variante gehen</span>')
            self.vgl_text.setText(f'<b style="color:{F.marke}">A: {a.kennung}</b>{herkunft}{jetzt}')
            self.vergleichknopf.setText("Diese als A merken")
        else:
            self.vergleichknopf.setText("Als Vergleich A merken")
        self.vgl_leiste.setVisible(bool(a))
        self.vgl_modus.setEnabled(self._hat_vergleich())
        self._bildarten_setzen()
        self._details()

    # -- Kennwerte --------------------------------------------------------------
    def _details(self):
        if not self.variante:
            return
        # Einzeln + Leertaste: rechts stehen die Werte der Variante, deren Bild man sieht
        zeige_a = self.zeige_vergleich and self._hat_vergleich()
        v = self.vergleich if zeige_a else self.variante
        w = v.werte
        self.kennung.setText(f"A · {v.kennung}" if zeige_a else v.kennung)
        self.kennung.setStyleSheet(f"color: {F.marke};" if zeige_a else "")
        teile = [f"Generation {v.generation}", f"Variante {v.nummer}"]
        if v.platz:
            teile.append(f"Platz {v.platz}")
        if v.uebernommen_von:
            teile.append(f"unverändert übernommen von {v.uebernommen_von}")
        self.kennzeile.setText("   ·   ".join(teile))

        ziel = v.ziel or (self.lauf.ziel if self.lauf else None)
        farbe = None
        unter = ""
        if v.abtrieb is not None and ziel:
            farbe = F.gut if v.abtrieb >= ziel else F.schlecht
            unter = f"Ziel {_zahl(ziel, 1)}  ·  {v.abtrieb / ziel * 100:.0f} % erreicht"
        if v.winkel_nutzbar is False:
            farbe = F.warnung
            unter = "unruhig – nicht nutzbar"
        # 23.11.2026: daneben c_l bezogen auf die Gesamtlänge (vergleichbar mit der Literatur)
        cl_sehne = v.abtrieb_sehne
        if cl_sehne is not None:
            unter = (unter + "  ·  " if unter else "") + f"c_l (Sehne) {_zahl(cl_sehne, 2)}"
        self.kpi_abtrieb.setzen(_zahl(v.abtrieb, 3), unter, farbe)
        self.kpi_widerstand.setzen(_zahl(v.widerstand, 4), "am gewählten Winkel")
        self.kpi_gleitzahl.setzen(_zahl(v.gleitzahl, 1), "")
        rw = w.get("repraesentant_winkel_grad")
        interp = " (interpoliert)" if w.get("repraesentant_interpoliert") == "ja" else ""
        self.kpi_winkel.setzen(f"{rw:+.1f}°".replace(".", ",") if isinstance(rw, float) else "–",
                               interp.strip(" ()") or "Drehung um die Main-Nase")

        def ja_nein(x, gut="ja"):
            return (str(x), F.gut if str(x) == gut else F.schlecht) if x not in (None, "") else ("–", None)
        rueck = w.get("rueckstroemung")
        zeilen = [
            [("Rückströmung ganzer Flügel", None), (_zahl(rueck * 100 if isinstance(rueck, float) else None, 1, " %"),
                                      (F.gut if rueck < 0.05 else F.warnung if rueck < 0.1 else F.schlecht)
                                      if isinstance(rueck, float) else None)],
            [("Cp min", None), (_zahl(w.get("cp_min"), 2), None)],
            [("y+ max (irgendwo am Flügel)", None), (_zahl(w.get("yplus_max"), 2), (F.gut if (w.get("yplus_max") or 9) < 1 else F.warnung)
                                 if isinstance(w.get("yplus_max"), float) else None)],
            [("Iterationen", None), (_zahl(w.get("iterationen"), 0), None)],
            [("Konvergiert", None), ja_nein(w.get("konvergiert"))],
            [("Zellen", None), (f"{w['zellen_master']:,.0f}".replace(",", ".")
                                if isinstance(w.get("zellen_master"), float) else "–", None)],
            [("Rechenzeit", None), (_zahl((w.get("dauer_s") or 0) / 60 if w.get("dauer_s") else None, 0, " min"), None)],
        ]
        hinweise = str(w.get("sweep_hinweise", "") or "")
        self.tab_rechnung.fuellen(zeilen)
        wtext = (f"{rw:+.1f}°".replace(".", ",").replace("+0,0", "0") if isinstance(rw, float) else "")
        self.rechnung_titel.setText("RECHNUNG" + (f"  ·  AM GEWÄHLTEN WINKEL {wtext}" if wtext else ""))
        self._element_tabelle(v, rw)

        geo = []
        for e in v.elemente:
            geo.append([(e.name, None), (_zahl(e.sehne_mm, 0), None),
                        (_zahl(e.winkel_grad, 1), None),
                        (_zahl(e.overlap_mm, 1) if e.overlap_mm is not None else "–", None),
                        (_zahl(e.spalt_mm, 1) if e.spalt_mm is not None else "–", None)])
        self.tab_geo.fuellen(geo)

        ww = []
        for z in v.winkel:
            st = str(z.get("stationaer", ""))
            ok = str(z.get("status", "")) == "ok"
            r = z.get("rueckstroemung")
            wg = z.get("winkel_grad")
            # V4 (23.11.2026): Klasse ruhig / periodisch / driftend, wenn vorhanden
            kl = str(z.get("unruhe", "") or "")
            if kl:
                text_kl = {"periodisch": "periodisch (Mittel genutzt)"}.get(kl, kl)
                farbe_kl = F.gut if kl == "ruhig" else F.warnung if kl == "periodisch" else F.schlecht
            else:
                text_kl = "ruhig" if st == "ja" else "unruhig" if ok else str(z.get("status", ""))
                farbe_kl = F.gut if st == "ja" else F.schlecht
            ww.append([(("0°" if abs(wg) < 1e-9 else f"{wg:+g}°") if isinstance(wg, float) else "?", None),
                       (_zahl(z.get("abtrieb"), 3) if ok else "–", None),
                       (_zahl(z.get("widerstand"), 4) if ok else "–", None),
                       (_zahl(r * 100 if isinstance(r, float) else None, 1, " %"), None),
                       (text_kl, farbe_kl)])
        self.tab_winkel.fuellen(ww)

        her = []
        art = str(v.stamm.get("art", "") or "")
        if art:
            her.append({"start": "Startpopulation", "kind": "Kreuzung zweier Eltern"}.get(art, art.capitalize()))
        eltern = str(v.stamm.get("eltern", "") or "")
        if eltern:
            her.append("Eltern: " + eltern.replace("+", " + "))
        aend = str(v.stamm.get("wichtigste_aenderung", "") or "")
        if aend:
            her.append("Größte Änderung: " + aend)
        if hinweise:
            her.append(f'<span style="color:{F.text_3}">' + hinweise.replace(" | ", "<br>") + "</span>")
        self.herkunft.setText("<br>".join(her) or "–")
        self._vergleich_tabellen()
        self._bild_zeigen()

    def _wand_werte(self, pfad: Path):
        """wand.auswerten mit Zwischenspeicher (je Datei und Änderungszeit)."""
        from .. import wand as wand_modul
        try:
            schl = ("wandwerte", str(pfad), pfad.stat().st_mtime)
        except OSError:
            return None
        if schl not in self._cache:
            try:
                self._cache[schl] = wand_modul.auswerten(pfad)
            except Exception:                # noqa: BLE001 - dann eben ohne Tabelle
                self._cache[schl] = None
        return self._cache[schl]

    def _element_tabelle(self, v: daten.Variante, rw):
        """[V24] y+ und Ablösung je Element am gewählten Winkel (sonst am ersten)."""
        wandbilder = [b for b in v.bilder() if b.groesse == "Wand"]
        if not wandbilder:
            self.tab_element.fuellen([])
            self.tab_element.setVisible(False)
            self.element_hinweis.setText("Erst ab Makro V24 – die Rechnung legt dann je Winkel "
                                         "eine Wandtabelle ab (wand_AOA_k.csv).")
            return
        ziel = daten.winkel_schluessel(rw) if isinstance(rw, float) else None
        bild = next((b for b in wandbilder if b.winkel == ziel), wandbilder[0])
        ww = self._wand_werte(bild.pfad)
        self.tab_element.setVisible(ww is not None)
        if ww is None:
            self.element_hinweis.setText("Wandtabelle nicht lesbar: " + bild.pfad.name)
            return
        namen = [e.name for e in v.elemente]
        zeilen = []
        for e in ww.elemente:
            name = namen[e.nummer - 1] if e.nummer <= len(namen) else e.name
            r = e.rueckstroemung_saugseite
            zeilen.append([(name, None),
                           (_zahl(e.yplus_max, 1), F.gut if e.yplus_max < 1 else F.warnung),
                           (_zahl(r * 100, 0, " %"), F.gut if r < 0.05 else F.warnung if r < 0.2 else F.schlecht),
                           ("liegt an" if e.abloesung_ab_xc is None else _zahl(e.abloesung_ab_xc, 2),
                            F.gut if e.abloesung_ab_xc is None else F.schlecht)])
        self.tab_element.fuellen(zeilen)
        wtext = bild.winkel.replace(".", ",").replace("+0,0", "0") + "°" if bild.winkel else ""
        self.element_hinweis.setText(
            f"Bei {wtext}. Rückströmung nur auf der Saugseite, ohne Nase, als Anteil der Sehne. "
            "„Ablösung ab“ = x/c, ab dem die Rückströmung bis zur Hinterkante reicht "
            "(0 = Nase, 1 = Hinterkante).")

    def _vergleich_tabellen(self):
        """Rechts oben: A gegen die aktuelle Variante, mit Unterschied."""
        if not self._hat_vergleich():
            self.vgl_kasten.hide()
            return
        a, j = self.vergleich, self.variante

        def zeile(name, wa, wj, stellen, besser=None, prozent=True, einheit=""):
            """besser: +1 = groesser ist besser, -1 = kleiner ist besser, None = neutral."""
            if not isinstance(wa, (int, float)) or not isinstance(wj, (int, float)):
                return [(name, None), (_zahl(wa, stellen, einheit), F.text_2),
                        (_zahl(wj, stellen, einheit), None), ("–", None)]
            d = wj - wa
            if prozent and abs(wa) > 1e-12:
                text = f"{d / abs(wa) * 100:+.0f} %"      # Kennwerte: relativ
            else:
                text = f"{d:+.{stellen}f}".replace(".", ",") + einheit
            farbe = None
            if besser is not None and abs(d) > 10 ** -stellen / 2:
                farbe = F.gut if d * besser > 0 else F.schlecht
            return [(name, None), (_zahl(wa, stellen, einheit), F.text_2),
                    (_zahl(wj, stellen, einheit), None), (text, farbe or F.text_2)]

        def rw(v):
            x = v.werte.get("repraesentant_winkel_grad")
            return x if isinstance(x, float) else None

        def rueck(v):
            x = v.werte.get("rueckstroemung")
            return x * 100 if isinstance(x, float) else None

        zeilen = [zeile("Abtrieb", a.abtrieb, j.abtrieb, 3, +1),
                  zeile("Cd", a.widerstand, j.widerstand, 4, -1),
                  zeile("Abtrieb/Cd", a.gleitzahl, j.gleitzahl, 1, +1),
                  zeile("Winkel", rw(a), rw(j), 1, None, prozent=False, einheit="°"),
                  zeile("Rückströmung", rueck(a), rueck(j), 1, -1, prozent=False, einheit=" %")]
        self.tab_vgl.fuellen(zeilen)

        geo = []
        if len(a.elemente) == len(j.elemente):
            for ea, ej in zip(a.elemente, j.elemente):
                for name, attr, einheit in (("Sehne", "sehne_mm", " mm"), ("Winkel", "winkel_grad", "°"),
                                            ("Overlap", "overlap_mm", " mm"), ("Spalt", "spalt_mm", " mm")):
                    wa, wj = getattr(ea, attr), getattr(ej, attr)
                    if isinstance(wa, float) and isinstance(wj, float) and abs(wj - wa) >= 0.05:
                        kurz = ej.name.replace("Hauptelement", "Main")
                        geo.append(zeile(f"{kurz} · {name}", wa, wj, 1, None, prozent=False,
                                         einheit="°" if einheit == "°" else ""))
            fuss = ("" if geo else "Die Geometrie ist gleich (Unterschiede unter 0,05).")
        else:
            fuss = (f"A hat {len(a.elemente)} Elemente, die aktuelle {len(j.elemente)} – "
                    "die Geometrie lässt sich nicht Zeile für Zeile vergleichen.")
        self.vgl_geo_titel.setVisible(bool(geo))
        self.tab_vgl_geo.setVisible(bool(geo))
        if geo:
            self.tab_vgl_geo.fuellen(geo)
        gruen, rot = F.gut, F.schlecht
        self.vgl_fuss.setText((fuss + "  " if fuss else "Längen in mm.  ") +
                              f'<span style="color:{gruen}">grün</span> = besser als A, '
                              f'<span style="color:{rot}">rot</span> = schlechter. '
                              "Abtrieb, Cd und Abtrieb/Cd: Unterschied in Prozent von A.")
        self.vgl_fuss.setTextFormat(Qt.RichText)
        self.vgl_kasten.show()


def _titelleiste_dunkel(fenster: QWidget, dunkel: bool) -> None:
    """Windows 10/11: schwarze Titelleiste im Dark Mode."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        wert = ctypes.c_int(1 if dunkel else 0)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(int(fenster.winId()), attr,
                                                       ctypes.byref(wert), ctypes.sizeof(wert))
    except Exception:
        pass


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeefholtDynamics.AeroTool")
        except Exception:
            pass
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("AeroTool")
    app.setOrganizationName("Deefholt Dynamics")
    from PySide6.QtGui import QIcon
    app.setWindowIcon(QIcon(str(ASSETS / "dd_zeichen.svg")))
    start = Path(argv[1]) if len(argv) > 1 else None
    fenster = AeroTool(start)
    anpassung.fenster_einpassen(fenster, fenster.einst)     # Groesse aus dem Bildschirm
    anpassung.bildschirm_beobachten(fenster)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
