"""AeroTool auf jedem Bildschirm (Wunsch Marco 25.11.2026: kleiner Laptop-Bildschirm).

- fenster_einpassen(): Groesse aus dem Bildschirm, auf dem das Fenster aufgeht.
  Ist er kleiner als die Wunschgroesse (1560 x 940), oeffnet das Fenster
  maximiert. Eine gemerkte Groesse/Lage gilt nur, wenn sie ganz auf einen
  heutigen Bildschirm passt (sonst war der Laptop z. B. am grossen Monitor).
- bildschirm_beobachten(): Wird das Fenster auf einen kleineren Bildschirm
  geschoben, wird es eingepasst statt ueber den Rand zu ragen.
- FlussLayout: Knoepfe nebeneinander, bei zu wenig Breite in die naechste
  Zeile (wie Woerter in einem Absatz).
- rollbar(): Sicherheitsnetz fuer jede Seite - passt sie trotz allem nicht,
  erscheinen Rollbalken, statt dass das Fenster breiter als der Bildschirm wird.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QFrame, QLayout, QScrollArea, QSizePolicy, QWidget, QWidgetItem

WUNSCH = QSize(1560, 940)        # bisherige feste Startgroesse
MINDEST = QSize(640, 420)        # kleiner geht das Fenster nicht
RAND = 0.96                       # Anteil des Bildschirms, wenn nicht maximiert

# Unterhalb dieser Fensterbreiten wird die Kopfzeile schmaler
KOPF_OHNE_UNTERTITEL = 1500
KOPF_KURZE_KNOEPFE = 1280
KOPF_OHNE_WORTMARKE = 1100


class FlussLayout(QLayout):
    """Elemente nebeneinander; reicht die Breite nicht, geht es in der naechsten
    Zeile weiter. Mindestbreite = breitestes einzelnes Element."""

    def __init__(self, parent: QWidget | None = None, abstand: int = 10, zeilenabstand: int = 8):
        super().__init__(parent)
        self._elemente: list = []
        self._abstand, self._zeilenabstand = abstand, zeilenabstand
        self.setContentsMargins(0, 0, 0, 0)

    # -- QLayout-Pflichten ------------------------------------------------
    def addItem(self, item):
        self._elemente.append(item)

    def addWidget(self, w: QWidget):                      # noqa: N802 (Qt-Name)
        self.addChildWidget(w)
        self.addItem(QWidgetItem(w))

    def count(self):
        return len(self._elemente)

    def itemAt(self, i):
        return self._elemente[i] if 0 <= i < len(self._elemente) else None

    def takeAt(self, i):
        return self._elemente.pop(i) if 0 <= i < len(self._elemente) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    # Bewusst KEIN heightForWidth: das wuerde sich bis zur Seite fortpflanzen, die
    # dann ihre Wunschhoehen statt Mindesthoehen meldet (unnoetige Rollbalken).
    # Stattdessen fuehrt das Feld seine eigene Mindesthoehe nach.
    def setGeometry(self, rect):
        super().setGeometry(rect)
        h = self._ordnen(rect, nur_messen=False)
        feld = self.parentWidget()
        if feld is not None and h > 0 and feld.minimumHeight() != h:
            feld.setMinimumHeight(h)

    def sizeHint(self):
        # bevorzugt: alles in einer Zeile
        sichtbar = [e for e in self._elemente if not e.isEmpty()]
        b = sum(e.sizeHint().width() for e in sichtbar) + self._abstand * max(0, len(sichtbar) - 1)
        h = max((e.sizeHint().height() for e in sichtbar), default=0)
        m = self.contentsMargins()
        return QSize(b + m.left() + m.right(), h + m.top() + m.bottom())

    def minimumSize(self):
        s = QSize()
        for e in self._elemente:
            if not e.isEmpty():
                s = s.expandedTo(e.minimumSize())
        m = self.contentsMargins()
        s = s + QSize(m.left() + m.right(), m.top() + m.bottom())
        feld = self.parentWidget()
        if feld is not None:                    # nachgefuehrte Hoehe (mehrere Zeilen)
            s.setHeight(max(s.height(), feld.minimumHeight()))
        return s

    def hoehe_fuer(self, breite: int) -> int:
        """Hoehe bei dieser Breite (fuer Pruefungen)."""
        return self._ordnen(QRect(0, 0, breite, 0), nur_messen=True)

    def _ordnen(self, rect: QRect, nur_messen: bool) -> int:
        m = self.contentsMargins()
        x0, y = rect.x() + m.left(), rect.y() + m.top()
        rechts = rect.right() - m.right()
        x, zeilenhoehe = x0, 0
        for e in self._elemente:
            if e.isEmpty():
                continue
            g = e.sizeHint()
            if x > x0 and x + g.width() - 1 > rechts:          # passt nicht mehr: neue Zeile
                x, y = x0, y + zeilenhoehe + self._zeilenabstand
                zeilenhoehe = 0
            if not nur_messen:
                breite = min(g.width(), max(e.minimumSize().width(), rechts - x + 1))
                e.setGeometry(QRect(QPoint(x, y), QSize(breite, g.height())))
            x += g.width() + self._abstand
            zeilenhoehe = max(zeilenhoehe, g.height())
        return y + zeilenhoehe - rect.y() + m.bottom()


class Rolle(QScrollArea):
    """Rollbereich fuer eine ganze Seite. Anders als QScrollArea mit
    widgetResizable richtet er die Seite nur nach ihrer MINDESTgroesse aus:
    Seiten mit umbrechendem Text melden sonst eine Hoehe aus ihren Wunsch-
    groessen, und es gaebe Rollbalken, obwohl alles passt."""

    def __init__(self, seite: QWidget):
        super().__init__()
        self.setWidgetResizable(False)
        self.setWidget(seite)
        seite.installEventFilter(self)

    def _anpassen(self):
        seite = self.widget()
        if seite is None:
            return
        mindest = seite.minimumSizeHint().expandedTo(seite.minimumSize())
        frei = self.maximumViewportSize()
        # erst ohne Rollbalken versuchen, dann den Platz der Rollbalken abziehen
        b, h = max(frei.width(), mindest.width()), max(frei.height(), mindest.height())
        sb = self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent)
        if h > frei.height():
            b = max(frei.width() - sb, mindest.width())
        if b > frei.width():
            h = max(frei.height() - sb, mindest.height())
        if seite.size() != QSize(b, h):
            seite.resize(b, h)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._anpassen()

    def eventFilter(self, obj, ev):          # noqa: N802 (Qt-Name)
        from PySide6.QtCore import QEvent
        if obj is self.widget() and ev.type() in (QEvent.LayoutRequest, QEvent.Show):
            self._anpassen()
        return False


def rollbar(seite: QWidget) -> QScrollArea:
    """Seite in einen Rollbereich: Rollbalken nur, wenn die Seite wirklich nicht
    passt. Ohne Fokus, damit die Pfeiltasten beim AeroTool bleiben."""
    r = Rolle(seite)
    r.setFrameShape(QFrame.NoFrame)
    r.setFocusPolicy(Qt.NoFocus)
    r.setObjectName("seitenrolle")
    r.setStyleSheet("QScrollArea#seitenrolle { background: transparent; border: none; }")
    r.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return r


def _bildschirm(fenster: QWidget):
    """Der Bildschirm, auf dem das Fenster aufgeht: unter der Maus, sonst der Hauptbildschirm."""
    return (QGuiApplication.screenAt(QCursor.pos()) or fenster.screen()
            or QGuiApplication.primaryScreen())


def startgeometrie(verfuegbar: QRect, gemerkt: QRect | None = None,
                   wunsch: QSize = WUNSCH) -> tuple[QRect, bool]:
    """(Rechteck, maximiert?) fuer einen Bildschirm mit der freien Flaeche
    `verfuegbar` (ohne Taskleiste). Reine Rechnung - pruefbar ohne Bildschirm."""
    if gemerkt is not None and gemerkt.isValid() and verfuegbar.contains(gemerkt):
        return QRect(gemerkt), False
    if verfuegbar.width() < wunsch.width() or verfuegbar.height() < wunsch.height():
        return QRect(verfuegbar), True
    b = min(wunsch.width(), int(verfuegbar.width() * RAND))
    h = min(wunsch.height(), int(verfuegbar.height() * RAND))
    x = verfuegbar.x() + (verfuegbar.width() - b) // 2
    y = verfuegbar.y() + (verfuegbar.height() - h) // 2
    return QRect(x, y, b, h), False


def fenster_einpassen(fenster: QWidget, einst=None) -> None:
    """Fenster passend zum Bildschirm zeigen (statt fest 1560 x 940)."""
    fenster.setMinimumSize(MINDEST)
    frei = _bildschirm(fenster).availableGeometry()
    gemerkt = None
    if einst is not None:
        roh = einst.value("fenster_geometrie")
        if isinstance(roh, (QByteArray, bytes)) and einst.value("fenster_maximiert", False, type=bool) is False:
            probe = QWidget()
            if probe.restoreGeometry(QByteArray(roh)):
                gemerkt = probe.geometry()
            probe.deleteLater()
    rect, maximiert = startgeometrie(frei, gemerkt)
    if einst is not None and einst.value("fenster_maximiert", False, type=bool):
        maximiert = True
    fenster.setGeometry(rect)
    if maximiert:
        fenster.showMaximized()
    else:
        fenster.show()


def geometrie_merken(fenster: QWidget, einst) -> None:
    if einst is None:
        return
    einst.setValue("fenster_maximiert", fenster.isMaximized())
    if not fenster.isMaximized() and not fenster.isFullScreen():
        einst.setValue("fenster_geometrie", fenster.saveGeometry())


def bildschirm_beobachten(fenster: QWidget) -> None:
    """Wird das Fenster auf einen anderen Bildschirm geschoben: einpassen."""
    griff = fenster.windowHandle()
    if griff is None:
        return

    def gewechselt(schirm):
        if schirm is None or fenster.isMaximized() or fenster.isFullScreen():
            return
        frei = schirm.availableGeometry()
        g = fenster.frameGeometry()
        if g.width() <= frei.width() and g.height() <= frei.height():
            return
        fenster.showMaximized()

    griff.screenChanged.connect(gewechselt)


from PySide6.QtCore import QObject  # noqa: E402


class SeitenTeiler(QObject):
    """Verteilt die Breite eines waagerechten QSplitter mit drei Teilen so:
    Seitenspalten bekommen zuerst ihre Wunschbreite, die Mitte den Rest; reicht
    es nicht, werden die Seitenspalten bis zu ihrem Minimum schmaler (die Mitte
    behaelt mindestens `mitte_min`). Hat jemand den Teiler von Hand verschoben,
    bleibt seine Aufteilung (bis zum naechsten Programmstart)."""

    def __init__(self, teiler, links: tuple[int, int], rechts: tuple[int, int], mitte_min: int = 360):
        super().__init__(teiler)
        self.teiler, self.links, self.rechts, self.mitte_min = teiler, links, rechts, mitte_min
        self.von_hand = False
        self._setze = False
        teiler.splitterMoved.connect(self._verschoben)
        teiler.installEventFilter(self)

    @staticmethod
    def breiten(verfuegbar: int, links: tuple[int, int], rechts: tuple[int, int],
                mitte_min: int) -> list[int]:
        """[links, mitte, rechts] fuer `verfuegbar` Pixel (ohne Griffe). Reine Rechnung."""
        (l_min, l_wunsch), (r_min, r_wunsch) = links, rechts
        rest = verfuegbar - mitte_min
        l, r = l_wunsch, r_wunsch
        zu_viel = l + r - rest
        if zu_viel > 0:                     # Seiten anteilig bis zum Minimum kuerzen
            spiel_l, spiel_r = l - l_min, r - r_min
            spiel = spiel_l + spiel_r
            if spiel > 0:
                anteil = min(1.0, zu_viel / spiel)
                l -= round(spiel_l * anteil)
                r -= round(spiel_r * anteil)
        l, r = max(l, l_min), max(r, r_min)
        return [l, max(0, verfuegbar - l - r), r]

    def _verschoben(self, *_):
        if not self._setze:
            self.von_hand = True

    def anwenden(self):
        if self.von_hand or self.teiler.count() != 3:
            return
        griffe = self.teiler.handleWidth() * 2
        b = self.breiten(self.teiler.width() - griffe, self.links, self.rechts, self.mitte_min)
        self._setze = True
        try:
            self.teiler.setSizes(b)
        finally:
            self._setze = False

    def eventFilter(self, obj, ev):          # noqa: N802 (Qt-Name)
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.Resize:
            self.anwenden()
        return False
