"""
Seiten "Statistik", "Läufe vergleichen" und "Ergebnistabelle" im AeroTool
(22.11.2026, Wunsch Marco: alles in einer Oberfläche).

Die Rechenarbeit (Ergebnisse einlesen, Kennzahlen, Rangkorrelationen,
Vielfalt) läuft im Hintergrund (QThreadPool), damit das Fenster flüssig
bleibt. Ergebnisse werden je Lauf zwischengespeichert und nur neu berechnet,
wenn sich der Lauf geändert hat (Fingerabdruck wie beim Neu laden).

Grundlage sind fse_aero/statistik.py, fse_aero/sammeltabelle.py und
fse_aero/vielfalt.py - dieselben Funktionen wie Statistik_erstellen.bat und
Ergebnistabelle_erstellen.bat, die es damit nicht mehr braucht.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

from PySide6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QRunnable,
                            QSortFilterProxyModel, Qt, QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSplitter, QStackedWidget, QTableView, QTextBrowser,
                               QVBoxLayout, QWidget)

from . import daten


# ----------------------------------------------------------------------
# Hintergrundarbeit
# ----------------------------------------------------------------------

class _Bote(QObject):
    fertig = Signal(object, object, object)          # Schluessel, Ergebnis, Fehlertext


class _Auftrag(QRunnable):
    def __init__(self, bote: _Bote, schluessel, fn):
        super().__init__()
        self.bote, self.schluessel, self.fn = bote, schluessel, fn
        self.setAutoDelete(True)

    def run(self):
        try:
            erg = self.fn()
        except Exception as fehler:                  # noqa: BLE001 - als Text zurueckmelden
            self.bote.fertig.emit(self.schluessel, None, f"{type(fehler).__name__}: {fehler}")
            return
        self.bote.fertig.emit(self.schluessel, erg, None)


class Hintergrund(QObject):
    """Arbeit im Hintergrund; gleiche Auftraege laufen nur einmal."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bote = _Bote(self)
        self.bote.fertig.connect(self._fertig)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(4, (os.cpu_count() or 2) - 1)))
        self._wartend: dict = {}

    def starten(self, schluessel, fn, rueckruf) -> None:
        if schluessel in self._wartend:
            self._wartend[schluessel].append(rueckruf)
            return
        self._wartend[schluessel] = [rueckruf]
        self.pool.start(_Auftrag(self.bote, schluessel, fn))

    def beschaeftigt(self) -> bool:
        return bool(self._wartend)

    def _fertig(self, schluessel, erg, fehler):
        for r in self._wartend.pop(schluessel, []):
            try:
                r(erg, fehler)
            except RuntimeError:                     # Seite schon geschlossen
                pass

    def warten(self, ms: int = 60_000) -> None:
        """Fuer die Pruefungen: bis alles fertig ist."""
        self.pool.waitForDone(ms)
        for _ in range(5):
            QApplication.processEvents()


def _auswerten(ordner: Path) -> dict:
    """Ein Lauf: Zeilen je Variante, Kennzahlen und Vielfalt (laeuft im Hintergrund)."""
    from .. import statistik, vielfalt
    d = statistik.laden(ordner)
    k = statistik.kennzahlen(d) if d.zeilen else None
    try:
        vf = vielfalt.lesen(ordner)
    except Exception:                                # noqa: BLE001
        vf = None
    return {"d": d, "k": k, "vf": vf}


class Auswerter(QObject):
    """Gemeinsamer Zwischenspeicher der Auswertungen fuer alle Seiten."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hg = Hintergrund(self)
        self._cache: dict[str, tuple] = {}

    def vorhanden(self, ordner: Path, fp=None) -> dict | None:
        c = self._cache.get(str(ordner))
        if c is None:
            return None
        if fp is not None and c[0] != fp:
            return None
        return c[1]

    def holen(self, ordner: Path, rueckruf, fp=None) -> None:
        """rueckruf(ergebnis, fehler) - sofort, wenn aktuell im Speicher, sonst
        nach der Arbeit im Hintergrund."""
        ordner = Path(ordner)
        if fp is None:
            fp = daten.fingerabdruck(ordner)
        c = self._cache.get(str(ordner))
        if c is not None and c[0] == fp:
            rueckruf(c[1], None)
            return

        def fertig(erg, fehler):
            if erg is not None:
                self._cache[str(ordner)] = (fp, erg)
            rueckruf(erg, fehler)
        self.hg.starten(("lauf", str(ordner), fp), lambda: _auswerten(ordner), fertig)


def ergebnis_ordner() -> Path:
    """Wohin Excel und Berichte gehen: die Ablage im SharePoint (von
    AeroTool_starten.bat gesetzt), sonst der Testlauf-Ordner."""
    o = os.environ.get("FSE_ERGEBNISSE", "").strip()
    return Path(o) if o else Path.home() / "FSE_Testlauf" / "Ergebnisse_gesamt"


def oeffnen(pfad: Path) -> None:
    """Datei oder Ordner mit dem passenden Programm oeffnen (nicht in den Pruefungen)."""
    if os.environ.get("FSE_AEROTOOL_PRUEFUNG"):
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(pfad)))


def _datei_name(text: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_")[:80] or "Lauf"


def _knopf(text: str, tipp: str = "") -> QPushButton:
    k = QPushButton(text)
    k.setCursor(Qt.PointingHandCursor)
    k.setFocusPolicy(Qt.NoFocus)
    if tipp:
        k.setToolTip(tipp)
    return k


def mpl_stil(f) -> dict:
    """matplotlib-Stil passend zu Dark / Light des AeroTools."""
    return {"figure.facecolor": f.flaeche, "axes.facecolor": f.flaeche, "savefig.facecolor": f.flaeche,
            "text.color": f.text, "axes.labelcolor": f.text_2, "axes.edgecolor": f.linie_stark,
            "axes.titlecolor": f.text, "xtick.color": f.text_2, "ytick.color": f.text_2,
            "grid.color": f.linie_stark, "legend.labelcolor": f.text_2,
            "boxplot.whiskerprops.color": f.text_2, "boxplot.capprops.color": f.text_2,
            "boxplot.flierprops.markeredgecolor": f.text_2, "font.size": 8}


def _bericht_css(f) -> str:
    return (f"body{{color:{f.text};font-size:13px}} h1{{font-size:17px;margin:4px 0 10px}}"
            f"h2{{font-size:15px;color:{f.akzent};margin:18px 0 6px}}"
            f"h3{{font-size:13px;color:{f.text};margin:16px 0 4px}}"
            f"table{{border-collapse:collapse;margin:4px 0 10px}}"
            f"td,th{{border:1px solid {f.linie_stark};padding:3px 8px;text-align:right}}"
            f"th{{background:{f.karte};color:{f.text_2}}} td:first-child,th:first-child{{text-align:left}}"
            f"li{{margin:2px 0}} p{{color:{f.text_2}}}")


# ----------------------------------------------------------------------
# Seite Statistik
# ----------------------------------------------------------------------

ANSICHTEN = [("ueberblick", "Überblick"), ("verlauf", "Verlauf"), ("pareto", "Abtrieb / Widerstand"),
             ("konvergenz", "Konvergenz"), ("abloesung", "Ablösung"), ("einfluss", "Einfluss der Gene"),
             ("vielfalt", "Vielfalt")]


class StatistikSeite(QWidget):
    """Statistik des gewählten Laufs - dieselben Auswertungen wie im HTML-Bericht."""

    variante_gewaehlt = Signal(str, bool)            # Kennung, Doppelklick

    def __init__(self, farben, auswerter: Auswerter):
        super().__init__(objectName="transparent")
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        from .app import Segmente, _panel
        self._farben, self.aw = farben, auswerter
        self.ordner: Path | None = None
        self.erg: dict | None = None
        self._gezeichnet = None                      # (Ordner, Ansicht, Thema, id(erg))
        self._punkte = []                            # Pareto: (cd, cl, Kennung)
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(10)
        # Kopfleiste bricht bei wenig Breite um (kleine Bildschirme)
        from .anpassung import FlussLayout
        kopf_feld = QWidget(objectName="transparent")
        kopf = FlussLayout(kopf_feld, abstand=10, zeilenabstand=6)
        self.ansicht = Segmente()
        self.ansicht.setzen(ANSICHTEN, "ueberblick")
        self.ansicht.gewaehlt.connect(lambda _w: self._zeichnen())
        kopf.addWidget(self.ansicht)
        self.hinweis = QLabel("", objectName="leise")
        kopf.addWidget(self.hinweis)
        self.bildknopf = _knopf("Bild speichern …", "Die gezeigte Grafik als PNG speichern")
        self.bildknopf.clicked.connect(self._bild_speichern)
        kopf.addWidget(self.bildknopf)
        self.berichtknopf = _knopf("Bericht (HTML)", "Alle Grafiken und Tabellen dieses Laufs als "
                                   "HTML-Seite in den Ergebnisordner schreiben und öffnen")
        self.berichtknopf.clicked.connect(self._bericht)
        kopf.addWidget(self.berichtknopf)
        aussen.addWidget(kopf_feld)
        self.stapel = QStackedWidget()
        w, lay = _panel()
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(self.text)
        self.stapel.addWidget(w)
        # Je Grafik eine eigene Zeichenflaeche: einmal gezeichnet, ist das Zurueck-
        # schalten sofort da (matplotlib braucht sonst 0,2-0,5 s je Grafik)
        w, lay = _panel()
        self.grafiken = QStackedWidget()
        lay.addWidget(self.grafiken, 1)
        self._flaechen: dict[str, tuple] = {}
        for schl, _t in ANSICHTEN[1:]:
            fig = Figure(figsize=(10, 6), dpi=100)
            c = FigureCanvasQTAgg(fig)
            c.setStyleSheet("background: transparent;")
            c.mpl_connect("button_press_event", self._klick)
            self.grafiken.addWidget(c)
            self._flaechen[schl] = (fig, c)
        self.stapel.addWidget(w)
        aussen.addWidget(self.stapel, 1)
        self._stand: dict[str, tuple] = {}              # Ansicht -> was gezeichnet ist

    @property
    def fig(self):
        return self._flaechen.get(self.ansicht.wert(), next(iter(self._flaechen.values())))[0]

    @property
    def canvas(self):
        return self._flaechen.get(self.ansicht.wert(), next(iter(self._flaechen.values())))[1]

    # -- Daten -----------------------------------------------------------------
    def zeigen(self, ordner: Path | None, fp=None) -> None:
        if ordner is None:
            self.ordner, self.erg = None, None
            self._meldung("Kein Lauf gewählt.")
            return
        ordner = Path(ordner)
        neu = ordner != self.ordner
        self.ordner = ordner
        if neu:
            self.erg = None
        vorhanden = self.aw.vorhanden(ordner, fp)
        if vorhanden is not None:
            self._daten_da(ordner, vorhanden, None)
            return
        self.hinweis.setText("Werte den Lauf aus …")
        if self.erg is None:
            self._meldung("Werte den Lauf aus …  (läuft im Hintergrund, das Fenster bleibt bedienbar)")
        self.aw.holen(ordner, lambda e, f, o=ordner: self._daten_da(o, e, f), fp)

    def _daten_da(self, ordner, erg, fehler):
        if ordner != self.ordner:
            return                                   # inzwischen anderer Lauf gewaehlt
        if fehler or erg is None:
            self.erg = None
            self.hinweis.setText("")
            self._meldung(f"Auswertung nicht möglich: {fehler}")
            return
        self.erg = erg
        d, k = erg["d"], erg["k"]
        if k is None:
            self.hinweis.setText("")
            self._meldung("Für diesen Lauf gibt es noch keine Ergebnisse.")
            return
        teile = [f"{k['gerechnet']} von {k['varianten']} Varianten gerechnet"]
        if k.get("ohne_nutzbaren_winkel") is not None:
            teile.append(f"{k['ohne_nutzbaren_winkel']} ohne nutzbaren Winkel")
        if k.get("bester_nutzbar"):
            teile.append(f"bester nutzbar {k['bester_nutzbar']} (c_L {k['bester_nutzbar_cl']:.3f})")
        self.hinweis.setText("   ·   ".join(teile))
        self._gezeichnet = None
        self._zeichnen()

    def _meldung(self, text: str):
        self.stapel.setCurrentIndex(0)
        f = self._farben()
        self.text.setHtml(f'<p style="color:{f.text_2};font-size:14px">{text}</p>')
        self._gezeichnet = None

    # -- Zeichnen ----------------------------------------------------------------
    def thema(self):
        self._gezeichnet = None
        self._stand.clear()
        if self.erg is not None:
            self._zeichnen()

    def _zeichnen(self):
        if self.erg is None or self.erg.get("k") is None or not self.isVisible() and self._gezeichnet:
            return
        f = self._farben()
        ansicht = self.ansicht.wert()
        if ansicht != "ueberblick":
            self.grafiken.setCurrentWidget(self._flaechen[ansicht][1])
        schl = (str(self.ordner), f.name, id(self.erg), self.grafiken.width() // 40,
                self.grafiken.height() // 40)
        self._gezeichnet = schl
        if self._stand.get(ansicht) == schl:
            self.stapel.setCurrentIndex(0 if ansicht == "ueberblick" else 1)
            self.bildknopf.setEnabled(ansicht != "ueberblick")
            return
        self._stand[ansicht] = schl
        from .. import statistik
        d, k = self.erg["d"], self.erg["k"]
        self.bildknopf.setEnabled(ansicht != "ueberblick")
        if ansicht == "ueberblick":
            self.stapel.setCurrentIndex(0)
            md = statistik.bericht([d], [k], {})
            self.text.setHtml(statistik.als_html(md, d.name, stil=_bericht_css(f)))
            return
        self.stapel.setCurrentIndex(1)
        import matplotlib
        fig = self.fig
        fig.clear()
        if ansicht == "pareto":
            self._punkte = []
        with matplotlib.rc_context(mpl_stil(f)):
            fig.set_facecolor(f.flaeche)
            try:
                if ansicht == "vielfalt":
                    from .. import vielfalt
                    if self.erg.get("vf") is None:
                        fig.text(0.5, 0.5, "Für diesen Lauf gibt es keine Gene (evaluations.csv).",
                                 ha="center", color=f.text_2)
                    else:
                        vielfalt.figur(self.erg["vf"], fig, farben={
                            "grund": f.flaeche, "text": f.text, "text_2": f.text_2,
                            "linie": f.linie, "akzent": f.akzent})
                else:
                    {"verlauf": statistik.bild_verlauf, "pareto": statistik.bild_pareto,
                     "konvergenz": statistik.bild_konvergenz, "abloesung": statistik.bild_abloesung,
                     "einfluss": statistik.bild_einfluss}[ansicht](d, fig)
                    if ansicht == "pareto":
                        self._punkte = [(statistik._f(z.get("cd")), statistik._f(z.get("cl_nutzbar")),
                                         z["kennung"]) for z in d.ok]
            except Exception as fehler:              # noqa: BLE001 - Anzeige statt Absturz
                fig.clear()
                fig.text(0.5, 0.5, f"Grafik nicht darstellbar: {fehler}", ha="center", color=f.text_2)
        self.canvas.draw_idle()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # nach dem Groesse-Aendern sauber neu zeichnen (verzoegert, damit Ziehen fluessig bleibt)
        if not hasattr(self, "_nachzeichnen"):
            self._nachzeichnen = QTimer(self, singleShot=True, interval=250)
            self._nachzeichnen.timeout.connect(self._zeichnen)
        self._nachzeichnen.start()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._zeichnen()

    def _klick(self, ereignis):
        if self.ansicht.wert() != "pareto" or not self._punkte or ereignis.inaxes is None \
                or ereignis.button != 1:
            return
        ax = ereignis.inaxes
        bester, abstand = None, 18.0
        for x, y, kennung in self._punkte:
            if x is None or y is None:
                continue
            px, py = ax.transData.transform((x, y))
            dd = ((px - ereignis.x) ** 2 + (py - ereignis.y) ** 2) ** 0.5
            if dd < abstand:
                bester, abstand = kennung, dd
        if bester:
            self.variante_gewaehlt.emit(bester, bool(ereignis.dblclick))

    # -- Knoepfe -----------------------------------------------------------------
    def _bild_speichern(self):
        if self.erg is None:
            return
        name = f"{_datei_name(self.erg['d'].name)}_{self.ansicht.wert()}.png"
        start = str(ergebnis_ordner() / name)
        ziel, _ = QFileDialog.getSaveFileName(self, "Grafik speichern", start, "PNG (*.png)")
        if ziel:
            if not ziel.lower().endswith(".png"):
                ziel += ".png"
            Path(ziel).parent.mkdir(parents=True, exist_ok=True)
            self.fig.savefig(ziel, dpi=150, facecolor=self.fig.get_facecolor())
            self.hinweis.setText(f"Gespeichert: {ziel}")

    def _bericht(self):
        if self.ordner is None:
            return
        from .. import statistik
        name = self.erg["d"].name if self.erg else self.ordner.name
        ziel = ergebnis_ordner() / "Statistik" / _datei_name(name)
        self.berichtknopf.setEnabled(False)
        self.hinweis.setText("Schreibe den Bericht …")
        ordner = self.ordner

        def fertig(erg, fehler):
            self.berichtknopf.setEnabled(True)
            if fehler:
                self.hinweis.setText(f"Bericht nicht möglich: {fehler}")
                return
            datei = Path(erg["ziel"]) / "Statistik.html"
            self.hinweis.setText(f"Bericht: {datei}")
            oeffnen(datei)
        self.aw.hg.starten(("bericht", str(ordner), str(ziel)),
                           lambda: statistik.auswerten([ordner], ziel, namen=[name], melden=lambda _t: None),
                           fertig)


# ----------------------------------------------------------------------
# Seite Laeufe vergleichen
# ----------------------------------------------------------------------

VERGLEICH_SPALTEN = ["Lauf", "Varianten", "gerechnet", "Ausfälle", "bester c_L (nutzbar)", "c_D",
                     "ohne nutzb. Winkel", "Schwankung 0°", "konvergiert", "Vielfalt", "Zeit je Var."]


class VergleichSeite(QWidget):
    """Mehrere Läufe nebeneinander: Kennzahlentabelle und Vergleichsgrafik."""

    def __init__(self, farben, auswerter: Auswerter, einst):
        super().__init__(objectName="transparent")
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        from PySide6.QtWidgets import QTableWidget
        from .app import _panel
        self._farben, self.aw, self.einst = farben, auswerter, einst
        self._laeufe: list[tuple[str, str]] = []
        self._ergebnisse: dict[str, dict] = {}
        aussen = QHBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(14)
        links, ll = _panel()
        links.setMinimumWidth(240)             # kleine Bildschirme
        links.setMaximumWidth(360)
        ll.addWidget(QLabel("LÄUFE", objectName="abschnitt"))
        self.liste = QListWidget()
        self.liste.setFocusPolicy(Qt.NoFocus)
        self.liste.itemChanged.connect(lambda _it: self._auswahl_geaendert())
        ll.addWidget(self.liste, 1)
        zeile = QHBoxLayout()
        alle = _knopf("Alle")
        alle.clicked.connect(lambda: self._alle(True))
        keine = _knopf("Keine")
        keine.clicked.connect(lambda: self._alle(False))
        zeile.addWidget(alle)
        zeile.addWidget(keine)
        ll.addLayout(zeile)
        self.berichtknopf = _knopf("Bericht (HTML) für die Auswahl",
                                   "Grafiken und Tabellen aller angehakten Läufe als HTML-Seite")
        self.berichtknopf.clicked.connect(self._bericht)
        ll.addWidget(self.berichtknopf)
        aussen.addWidget(links)
        rechts = QVBoxLayout()
        rechts.setSpacing(12)
        w, lay = _panel()
        lay.addWidget(QLabel("KENNZAHLEN", objectName="abschnitt"))
        self.tabelle = QTableWidget(0, len(VERGLEICH_SPALTEN), objectName="daten")
        self.tabelle.setHorizontalHeaderLabels(VERGLEICH_SPALTEN)
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.verticalHeader().setDefaultSectionSize(26)
        self.tabelle.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabelle.setSelectionMode(QAbstractItemView.NoSelection)
        self.tabelle.setFocusPolicy(Qt.NoFocus)
        self.tabelle.setAlternatingRowColors(True)
        self.tabelle.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lay.addWidget(self.tabelle, 1)
        self.hinweis = QLabel("Läufe links anhaken.", objectName="leise")
        lay.addWidget(self.hinweis)
        rechts.addWidget(w, 2)
        w, lay = _panel()
        self.fig = Figure(figsize=(10, 4), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setStyleSheet("background: transparent;")
        lay.addWidget(self.canvas, 1)
        rechts.addWidget(w, 3)
        aussen.addLayout(rechts, 1)
        self._zeichen_uhr = QTimer(self, singleShot=True, interval=60)
        self._zeichen_uhr.timeout.connect(self._zeichnen)

    def aktualisieren(self, laeufe: list[tuple[str, str]], aktuell: str | None = None) -> None:
        """laeufe: (Name, Pfad) wie in der Laufauswahl oben."""
        if laeufe == self._laeufe and self.liste.count():
            self._auswahl_geaendert()
            return
        self._laeufe = list(laeufe)
        gemerkt = self.einst.value("vergleich_laeufe", []) or []
        if isinstance(gemerkt, str):
            gemerkt = [gemerkt]
        if not gemerkt and aktuell:
            gemerkt = [aktuell]
        self.liste.blockSignals(True)
        self.liste.clear()
        projekte = [n.split(" / ")[0] for n, _p in laeufe]
        for name, pfad in laeufe:
            kurz = name.split(" / ")[0]
            it = QListWidgetItem(kurz if projekte.count(kurz) == 1 else name)
            it.setToolTip(pfad)
            it.setData(Qt.UserRole, pfad)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if pfad in gemerkt else Qt.Unchecked)
            self.liste.addItem(it)
        self.liste.blockSignals(False)
        self._auswahl_geaendert()

    def _alle(self, an: bool):
        self.liste.blockSignals(True)
        for i in range(self.liste.count()):
            self.liste.item(i).setCheckState(Qt.Checked if an else Qt.Unchecked)
        self.liste.blockSignals(False)
        self._auswahl_geaendert()

    def gewaehlt(self) -> list[str]:
        return [self.liste.item(i).data(Qt.UserRole) for i in range(self.liste.count())
                if self.liste.item(i).checkState() == Qt.Checked]

    def _auswahl_geaendert(self):
        wahl = self.gewaehlt()
        self.einst.setValue("vergleich_laeufe", wahl)
        if not wahl:
            self.hinweis.setText("Läufe links anhaken.")
            self._zeichnen()
            return
        # holen() antwortet sofort aus dem Zwischenspeicher, wenn sich der Lauf
        # nicht geaendert hat - sonst wird er im Hintergrund neu ausgewertet
        for pfad in wahl:
            self.aw.holen(Path(pfad), lambda e, f, p=pfad: self._da(p, e, f))
        offen = [p for p in wahl if p not in self._ergebnisse]
        if offen:
            self.hinweis.setText(f"Werte {len(offen)} Lauf/Läufe aus …")
        self._zeichen_uhr.start()

    def _da(self, pfad, erg, fehler):
        if erg is not None:
            self._ergebnisse[pfad] = erg
        offen = [p for p in self.gewaehlt() if p not in self._ergebnisse]
        self.hinweis.setText(f"Werte {len(offen)} Lauf/Läufe aus …" if offen else
                             "Klick auf „Bericht“ schreibt alles als HTML-Seite.")
        self._zeichen_uhr.start()

    def thema(self):
        self._zeichnen()

    def _zeichnen(self):
        from .. import statistik
        f = self._farben()
        wahl = [p for p in self.gewaehlt() if self._ergebnisse.get(p, {}).get("k")]
        kz = [self._ergebnisse[p]["k"] for p in wahl]
        ds = [self._ergebnisse[p]["d"] for p in wahl]
        zeilen = []

        def z(w, stellen=3, einheit=""):
            if w is None or (isinstance(w, float) and not math.isfinite(w)):
                return "–"
            if isinstance(w, float):
                return f"{w:.{stellen}f}".replace(".", ",") + einheit
            return f"{w}{einheit}"
        bestes = max((k.get("bester_nutzbar_cl") or -1 for k in kz), default=None)
        for d, k in zip(ds, kz):
            vf = k.get("vielfalt") or []
            vielfalt = (f"{vf[0]['unterschied_prozent']:.0f} → {vf[-1]['unterschied_prozent']:.0f} %"
                        if vf else "–")
            je0 = next((w for w in k["konvergenz"]["je_winkel"] if abs(w["winkel"]) < 1e-9), None)
            cl = k.get("bester_nutzbar_cl")
            zeilen.append([
                (d.name.split(" / ")[0], None), (str(k["varianten"]), None), (str(k["gerechnet"]), None),
                (z(k.get("fehlerquote_prozent"), 0, " %"), None),
                (z(cl) + (f"  ({k['bester_nutzbar']})" if cl is not None else ""),
                 f.gut if cl is not None and cl == bestes else None),
                (z(k.get("bester_nutzbar_cd")), None),
                (f"{k['ohne_nutzbaren_winkel']} von {k['gerechnet']}"
                 if k.get("ohne_nutzbaren_winkel") is not None else "–", None),
                (z(je0.get("cl_schwankung_median_prozent") if je0 else None, 1, " %"), None),
                (z(k["konvergenz"].get("konvergiert_prozent"), 0, " %")
                 if k["konvergenz"].get("residuum_max_median") is not None else "–", None),
                (vielfalt, None), (z(k.get("rechenzeit_median_min"), 0, " min"), None)])
        from PySide6.QtWidgets import QTableWidgetItem
        self.tabelle.setRowCount(len(zeilen))
        for i, zeile in enumerate(zeilen):
            for j, (text, farbe) in enumerate(zeile):
                it = QTableWidgetItem(text)
                it.setTextAlignment(int((Qt.AlignLeft if j == 0 else Qt.AlignRight) | Qt.AlignVCenter))
                if farbe:
                    it.setForeground(QColor(farbe))
                self.tabelle.setItem(i, j, it)
        self.tabelle.resizeColumnsToContents()
        import matplotlib
        self.fig.clear()
        with matplotlib.rc_context(mpl_stil(f)):
            self.fig.set_facecolor(f.flaeche)
            if len(kz) >= 1:
                try:
                    statistik.bild_vergleich(ds, kz, self.fig)
                except Exception as fehler:          # noqa: BLE001
                    self.fig.text(0.5, 0.5, f"Grafik nicht darstellbar: {fehler}", ha="center")
            else:
                self.fig.text(0.5, 0.5, "Läufe links anhaken.", ha="center", color=f.text_2)
        self.canvas.draw_idle()

    def _bericht(self):
        from .. import statistik
        wahl = self.gewaehlt()
        if not wahl:
            return
        ziel = ergebnis_ordner() / "Statistik"
        self.berichtknopf.setEnabled(False)
        self.hinweis.setText("Schreibe den Bericht …")

        def fertig(erg, fehler):
            self.berichtknopf.setEnabled(True)
            if fehler:
                self.hinweis.setText(f"Bericht nicht möglich: {fehler}")
                return
            datei = Path(erg["ziel"]) / "Statistik.html"
            self.hinweis.setText(f"Bericht: {datei}")
            oeffnen(datei)
        self.aw.hg.starten(("bericht_vergleich", tuple(wahl)),
                           lambda: statistik.auswerten([Path(p) for p in wahl], ziel,
                                                       melden=lambda _t: None), fertig)


# ----------------------------------------------------------------------
# Seite Ergebnistabelle
# ----------------------------------------------------------------------

WICHTIGE_SPALTEN = ["lauf", "kennung", "generation", "eltern", "status", "zulaessig", "nutzbarer_winkel",
                    "platz", "cl_nutzbar", "winkel_nutzbar", "cd", "gleitzahl", "abloese_winkel",
                    "stationaer", "rueckstroemung", "cp_min", "yplus_max", "residuum_max", "konvergiert",
                    "dauer_min", "fehler"]


class ZeilenModell(QAbstractTableModel):
    """Viele Zeilen und Spalten schnell zeigen: nur das Sichtbare wird abgefragt."""

    def __init__(self, farben):
        super().__init__()
        self._farben = farben
        self.zeilen: list[dict] = []
        self.spalten: list[str] = []
        self._zahl: list[bool] = []

    def setzen(self, zeilen: list[dict], spalten: list[str]):
        """Texte und Sortierwerte einmal vorberechnen - data() wird sehr oft gefragt."""
        self.beginResetModel()
        self.zeilen, self.spalten = zeilen, spalten
        self._zahl = []
        for s in spalten:
            werte = [z.get(s) for z in zeilen if z.get(s) not in (None, "")]
            self._zahl.append(bool(werte) and all(isinstance(w, (int, float)) for w in werte))
        self._text = [[self._als_text(z.get(s)) for s in spalten] for z in zeilen]
        self._sort = [[self._sortwert(z.get(s), self._zahl[j]) for j, s in enumerate(spalten)]
                      for z in zeilen]
        self._ausrichtung = [int((Qt.AlignRight if zahl else Qt.AlignLeft) | Qt.AlignVCenter)
                             for zahl in self._zahl]
        self._farbspalte = [s in ("status", "zulaessig", "nutzbarer_winkel", "stationaer", "konvergiert")
                            for s in spalten]
        self.endResetModel()

    @staticmethod
    def _als_text(w) -> str:
        if w is None:
            return ""
        if isinstance(w, float):
            if not math.isfinite(w):
                return ""
            return (f"{w:.4g}" if abs(w) >= 1e-3 or w == 0 else f"{w:.2e}").replace(".", ",")
        return str(w)

    @staticmethod
    def _sortwert(w, zahl: bool):
        if zahl:
            return float(w) if isinstance(w, (int, float)) and math.isfinite(float(w)) else -1e300
        return "" if w is None else str(w)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.zeilen)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.spalten)

    def headerData(self, i, ori, rolle=Qt.DisplayRole):
        if ori == Qt.Horizontal:
            if rolle == Qt.DisplayRole:
                return self.spalten[i]
            if rolle == Qt.ToolTipRole:
                from .. import sammeltabelle
                return sammeltabelle.erklaerung(self.spalten[i]) or self.spalten[i]
        return None

    def data(self, idx, rolle=Qt.DisplayRole):
        r, c = idx.row(), idx.column()
        if rolle == Qt.DisplayRole:
            return self._text[r][c]
        if rolle == Qt.UserRole:                     # zum Sortieren
            return self._sort[r][c]
        if rolle == Qt.TextAlignmentRole:
            return self._ausrichtung[c]
        if rolle == Qt.ForegroundRole and self._farbspalte[c]:
            w = self._text[r][c]
            f = self._farben()
            if w in ("fehler", "fehlt"):
                return QColor(f.schlecht)
            if w in ("ja", "nein") and self.spalten[c] != "status":
                return QColor(f.gut if w == "ja" else f.text_3)
        return None


class TabellenSeite(QWidget):
    """Alle Varianten als Tabelle, sortier- und filterbar; Excel auf Knopfdruck."""

    variante_gewaehlt = Signal(str, str)             # Laufordner, Kennung

    def __init__(self, farben, auswerter: Auswerter):
        super().__init__(objectName="transparent")
        from .app import Segmente, _panel
        self._farben, self.aw = farben, auswerter
        self._ordner: Path | None = None
        self._alle: list[str] = []
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(10)
        from .anpassung import FlussLayout
        kopf_feld = QWidget(objectName="transparent")
        kopf = FlussLayout(kopf_feld, abstand=10, zeilenabstand=6)
        self.umfang = Segmente()
        self.umfang.setzen([("lauf", "Dieser Lauf"), ("alle", "Alle Läufe")], "lauf")
        self.umfang.gewaehlt.connect(lambda _w: self._laden())
        kopf.addWidget(self.umfang)
        self.spaltenwahl = Segmente()
        self.spaltenwahl.setzen([("kurz", "Wichtige Spalten"), ("alle", "Alle Spalten mit Genen")], "kurz")
        self.spaltenwahl.gewaehlt.connect(lambda _w: self._spalten_setzen())
        kopf.addWidget(self.spaltenwahl)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter, z. B. G05  oder  ja  oder  vertex")
        self.filter.setClearButtonEnabled(True)
        self.filter.setMinimumWidth(150)
        self.filter.setMaximumWidth(280)
        kopf.addWidget(self.filter)
        self.excelknopf = _knopf("Excel erstellen", "Alle Läufe als Excel-Datei (Varianten, Läufe, "
                                 "Erklärung der Spalten) und als CSV in den Ergebnisordner")
        self.excelknopf.clicked.connect(self._excel)
        kopf.addWidget(self.excelknopf)
        self.ordnerknopf = _knopf("Ergebnisordner öffnen")
        self.ordnerknopf.clicked.connect(
            lambda: (ergebnis_ordner().mkdir(parents=True, exist_ok=True),
                    oeffnen(ergebnis_ordner())))
        kopf.addWidget(self.ordnerknopf)
        aussen.addWidget(kopf_feld)
        w, lay = _panel()
        self.modell = ZeilenModell(farben)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.modell)
        self.proxy.setSortRole(Qt.UserRole)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self._filter_uhr = QTimer(self, singleShot=True, interval=200)
        self._filter_uhr.timeout.connect(lambda: self.proxy.setFilterFixedString(self.filter.text()))
        self.filter.textChanged.connect(lambda _t: self._filter_uhr.start())
        self.ansicht = QTableView(objectName="daten")
        self.ansicht.setModel(self.proxy)
        self.ansicht.setSortingEnabled(True)
        self.ansicht.setAlternatingRowColors(True)
        self.ansicht.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ansicht.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ansicht.setWordWrap(False)
        self.ansicht.verticalHeader().setVisible(False)
        self.ansicht.verticalHeader().setDefaultSectionSize(24)
        self.ansicht.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.ansicht.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        # Spaltenbreite nur aus den ersten Zeilen schaetzen - sonst dauert es bei
        # vielen Spalten Sekunden
        self.ansicht.horizontalHeader().setResizeContentsPrecision(25)
        self.ansicht.doubleClicked.connect(self._doppelklick)
        lay.addWidget(self.ansicht, 1)
        self.hinweis = QLabel("Doppelklick auf eine Zeile zeigt die Variante. Spaltenkopf: sortieren, "
                              "Maus darauf: Erklärung.", objectName="leise")
        lay.addWidget(self.hinweis)
        aussen.addWidget(w, 1)
        self._zeilen: list[dict] = []

    def zeigen(self, ordner: Path | None, alle: list[str], fp=None):
        self._ordner = Path(ordner) if ordner else None
        self._alle = list(alle)
        self._fp = fp
        self._laden()

    def _laden(self):
        pfade = ([str(self._ordner)] if self._ordner else []) if self.umfang.wert() == "lauf" else self._alle
        self._erwartet = pfade
        self._gesammelt: dict[str, list] = {}
        if not pfade:
            self.modell.setzen([], [])
            return
        for p in pfade:
            fp = self._fp if (self._ordner and p == str(self._ordner)) else None
            self.aw.holen(Path(p), lambda e, f, p=p, ew=pfade: self._da(ew, p, e, f), fp)
        offen = len(pfade) - len(self._gesammelt)
        if offen:
            self.hinweis.setText(f"Lese {offen} Lauf/Läufe ein …")

    def _da(self, erwartet, pfad, erg, fehler):
        if erwartet is not self._erwartet:
            return
        self._gesammelt[pfad] = erg["d"].zeilen if erg is not None else []
        self._fertig_pruefen()

    def _fertig_pruefen(self):
        if len(self._gesammelt) < len(self._erwartet):
            return
        self._zeilen = [z for p in self._erwartet for z in self._gesammelt.get(p, [])]
        self._spalten_setzen()
        self.hinweis.setText(f"{len(self._zeilen)} Varianten   ·   Doppelklick auf eine Zeile zeigt die "
                             "Variante   ·   Spaltenkopf: sortieren, Maus darauf: Erklärung")

    def _spalten_setzen(self):
        from .. import sammeltabelle
        alle = sammeltabelle._spalten(self._zeilen) if self._zeilen else []
        if self.spaltenwahl.wert() == "kurz":
            sp = [s for s in WICHTIGE_SPALTEN if s in alle]
            sp += [s for s in alle if s.split("@")[0] in ("cl", "cd", "stationaer") and "@" in s]
        else:
            sp = [s for s in alle if s != "lauf_ordner"]
        if self.umfang.wert() == "lauf" and "lauf" in sp:
            sp.remove("lauf")
        self.modell.setzen(self._zeilen, sp)
        # Spaltenbreiten selbst aus den Texten messen (resizeColumnsToContents fragt
        # jede Zelle mehrfach ab und ist bei vielen Spalten langsam)
        fm = self.ansicht.fontMetrics()
        h = self.ansicht.horizontalHeader()
        fm_kopf = h.fontMetrics()
        texte = self.modell._text[:80]
        for j, name in enumerate(sp):
            breite = max([fm_kopf.horizontalAdvance(name)] + [fm.horizontalAdvance(z[j]) for z in texte])
            h.resizeSection(j, min(260, breite + 26))

    def _doppelklick(self, idx):
        z = self.modell.zeilen[self.proxy.mapToSource(idx).row()]
        if z.get("kennung"):
            self.variante_gewaehlt.emit(str(z.get("lauf_ordner", "")), str(z["kennung"]))

    def _excel(self):
        from .. import sammeltabelle
        ziel = ergebnis_ordner()
        pfade = list(self._alle) or ([str(self._ordner)] if self._ordner else [])
        if not pfade:
            return
        self.excelknopf.setEnabled(False)
        self.hinweis.setText(f"Schreibe Excel mit {len(pfade)} Läufen …")

        def fertig(erg, fehler):
            self.excelknopf.setEnabled(True)
            if fehler:
                self.hinweis.setText(f"Excel nicht möglich: {fehler}"
                                     + ("  (Datei in Excel geöffnet?)" if "Permission" in fehler else ""))
                return
            datei = Path(erg["ziel"]) / (sammeltabelle.DATEI_EXCEL if erg.get("excel")
                                         else sammeltabelle.DATEI_VARIANTEN)
            self.hinweis.setText(f"Geschrieben: {datei}   ({erg['laeufe']} Läufe, {erg['varianten']} Varianten)"
                                 + ("" if erg.get("excel") else "  – nur CSV, openpyxl fehlt"))
            self._letzte_datei = datei
            oeffnen(datei)
        self.aw.hg.starten(("excel", tuple(pfade)),
                           lambda: sammeltabelle.erstellen([], ziel, melden=lambda _t: None,
                                                           laeufe=[Path(p) for p in pfade]), fertig)

    def thema(self):
        self.ansicht.viewport().update()
