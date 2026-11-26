"""
Aerodynamische Bewertung der Fluegelanordnung - reibungsfreies Panelverfahren.

Was hier gerechnet wird
-----------------------
Die Umstroemung wird als reibungsfrei und drehungsfrei angenommen. Damit
laesst sich das Stroemungsfeld aus einfachen Grundloesungen zusammensetzen,
die man auf die Profilkontur verteilt:

  * Quellen  erzeugen die Verdraengung - sie geben dem Profil seine Dicke.
  * Wirbel   erzeugen die Zirkulation - sie geben dem Profil seinen Auftrieb.

Die Kontur jedes Elements wird dafuer in viele gerade Stuecke ("Panels")
zerlegt. Auf jedem Panel sitzt eine konstante Quellstaerke, dazu kommt je
Element eine gemeinsame Wirbelstaerke. Gesucht sind diese Staerken, und zwar
so, dass zwei Bedingungen erfuellt sind:

  1. Durch die Oberflaeche stroemt nichts hindurch (eine Gleichung je Panel).
  2. An der Hinterkante stroemt die Luft sauber ab, statt um sie herum
     (Kutta-Bedingung, eine Gleichung je Element).

Das ergibt ein lineares Gleichungssystem, das in wenigen Millisekunden
geloest ist. Dieses Verfahren ist als Hess-Smith-Panelverfahren bekannt und
seit den 1960er Jahren das Arbeitspferd des Vorentwurfs.

Was es liefert - und was nicht
------------------------------
Geliefert werden Druckverteilung, Auftriebs- bzw. Abtriebsbeiwert je Element
und fuer die gesamte Anordnung, sowie die Lage des Druckpunkts.

Nicht geliefert wird Widerstand: ohne Reibung gibt es keine Grenzschicht,
also auch keinen Reibungswiderstand und keine Ablosung. Der ausgegebene
Druckwiderstand ist deshalb kein Ergebnis, sondern eine Rechenprobe - er
muss nahe null liegen (Paradoxon von d'Alembert). Ein Profil, das hier
traumhafte Werte erreicht, kann in Wirklichkeit laengst abgerissen sein.
Fuer diese Frage braucht es das spaetere CFD.

Der Bodeneffekt ist dagegen enthalten, und der ist bei einem Frontfluegel
alles andere als ein Detail: Der Boden wird durch Spiegelung der Quellen und
Wirbel an der Ebene y = 0 abgebildet ("Spiegelungsmethode"). Damit steht dort
automatisch keine Stroemung senkrecht zum Boden. Ob der Boden mitfaehrt oder
nicht, spielt reibungsfrei keine Rolle - nur die Undurchdringlichkeit zaehlt.

Koordinaten
-----------
Wie in wing.py: x nach hinten (Anstroemrichtung), y nach oben, y = 0 ist der
Boden, alles in Millimetern. Die Anstroemung kommt also aus -x.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from . import geometry
from .wing import PlacedElement

TWO_PI = 2.0 * np.pi
TINY = 1e-30

# Wie weit sich Ober- und Unterseite ueberschneiden duerfen, bevor die
# Geometrie als unbrauchbar gilt. An der Nase ist die Dicke exakt null,
# dort sind Rundungsreste unvermeidlich - deshalb nicht strikt null.
DICKE_TOLERANZ = 1e-6


class GeometryError(ValueError):
    """Die Geometrie laesst sich nicht sinnvoll umstroemen.

    Wichtig, dass das ein Fehler ist und kein stillschweigendes Ergebnis:
    Eine Kontur, deren Ober- und Unterseite sich kreuzen, ist kein Koerper.
    Das Gleichungssystem laesst sich formal trotzdem loesen und liefert dann
    Geschwindigkeiten vom Hundertfachen der Anstroemung und Auftriebsbeiwerte
    im vierstelligen Bereich - Zahlen, die auf den ersten Blick nach einem
    Durchbruch aussehen und in Wirklichkeit Unsinn sind.
    """


# ----------------------------------------------------------------------
# Ergebnisse
# ----------------------------------------------------------------------


@dataclass
class BodyResult:
    """Ergebnis fuer ein einzelnes Fluegelelement."""

    index: int
    name: str
    points: np.ndarray = field(repr=False)  # (N, 2) Panelmittelpunkte in mm
    cp: np.ndarray = field(repr=False)  # (N,) Druckbeiwert je Panel
    speed: np.ndarray = field(repr=False)  # (N,) Geschwindigkeit / Anstroemung
    upper: np.ndarray = field(repr=False)  # (N,) True = Saugseite-Zaehlrichtung
    cl: float = 0.0  # Auftriebsbeiwert, positiv = nach oben
    cd: float = 0.0  # Druckwiderstand (Rechenprobe, sollte ~0 sein)
    circulation: float = 0.0  # Zirkulation in mm^2/s bei Anstroemung 1

    @property
    def c_abtrieb(self) -> float:
        """Abtriebsbeiwert - fuer den Rennwagen die nuetzliche Vorzeichenwahl."""
        return -self.cl

    @property
    def cp_min(self) -> float:
        return float(self.cp.min())


@dataclass
class AeroResult:
    """Ergebnis der gesamten Anordnung. Alle Beiwerte auf c_ref bezogen."""

    bodies: list[BodyResult]
    cl: float = 0.0
    cd_druck: float = 0.0
    c_ref_mm: float = 1.0
    druckpunkt_mm: float = 0.0
    bodeneffekt: bool = True
    panels: int = 0
    rechenzeit_ms: float = 0.0
    residuum: float = 0.0  # groesste verbleibende Durchstroemung, sollte ~0 sein

    @property
    def c_abtrieb(self) -> float:
        return -self.cl

    @property
    def cp_min(self) -> float:
        return min((b.cp_min for b in self.bodies), default=0.0)

    def text(self) -> str:
        """Kurzfassung fuers Auge."""
        lines = [
            f"Abtriebsbeiwert cz = {self.c_abtrieb:.3f}  (bezogen auf "
            f"{self.c_ref_mm:.0f} mm Gesamttiefe)",
            f"Druckpunkt bei x = {self.druckpunkt_mm:.0f} mm",
            f"kleinster cp = {self.cp_min:.2f}",
        ]
        for body in self.bodies:
            lines.append(f"  {body.name}: cz = {body.c_abtrieb:.3f}, "
                         f"cp_min = {body.cp_min:.2f}")
        lines.append(f"{self.panels} Panels, {self.rechenzeit_ms:.0f} ms, "
                     f"Rechenprobe cd = {self.cd_druck:+.4f}")
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Kontur -> Panels
# ----------------------------------------------------------------------


def contour_for_panels(item: PlacedElement, panels_per_side: int | None = None,
                       close_te: bool = True) -> np.ndarray:
    """Baut aus einem platzierten Element den Knotenzug fuer die Panels.

    Reihenfolge: Hinterkante -> Oberseite -> Nase -> Unterseite -> zurueck.
    Die erste und die letzte Panel liegen damit an der Hinterkante, wo die
    Kutta-Bedingung gestellt wird. Der Zug ist offen gespeichert: das letzte
    Panel verbindet den letzten Knoten wieder mit dem ersten.

    close_te schliesst die Hinterkante fuer die Rechnung. Eine stumpfe
    Hinterkante (Parameter 13) ist eine Fertigungsvorgabe; reibungsfrei
    gerechnet wuerde die Stroemung dort unphysikalisch um die Stufe herum
    beschleunigen. Die Kontur wird dafuer an genau einem Punkt um wenige
    Zehntelmillimeter veraendert, auf den Auftrieb wirkt sich das nicht aus.
    """
    foil = item.profile
    x, y_upper, y_lower = foil.x, foil.y_upper.copy(), foil.y_lower.copy()

    # Reihenfolge ist wichtig: erst schliessen und pruefen, dann erst
    # vergroebern. Andersherum haengt das Urteil an der Panelzahl - eine
    # Kontur, die sich nur um Zehntelmillimeter kreuzt, faellt grob abgetastet
    # durch das Raster und gilt dann in der Live-Ansicht als brauchbar,
    # im Export aber nicht. Ob eine Geometrie ein Koerper ist, darf nicht
    # davon abhaengen, wie fein man sie gerade rechnet.
    if close_te:
        # Nicht einfach den letzten Punkt zusammenziehen: die Stuetzstellen
        # liegen an der Hinterkante extrem dicht, ein Versatz dort ergaebe
        # ein fast senkrechtes Panel und damit eine erfundene Saugspitze.
        # Stattdessen wird die Dicke ueber x^2 herausgenommen - genau die
        # Verteilung, mit der Parameter 13 sie hineingelegt hat.
        y_upper, y_lower = geometry.apply_te_thickness(x, y_upper, y_lower, 0.0)

    # Erst jetzt pruefen, nach dem Schliessen: Ein duennes Profil mit dicker
    # Hinterkante kann beim Schliessen hinten durchschlagen, Ober- und
    # Unterseite kreuzen sich dann. Das ist kein Koerper mehr.
    dicke = y_upper - y_lower
    duennste = float(np.min(dicke))
    if duennste < -DICKE_TOLERANZ:
        stelle = float(x[int(np.argmin(dicke))])
        hinweis = ""
        if close_te and stelle > 0.7:
            hinweis = (" - die Form hat hinten keine Dicke mehr uebrig, aus der"
                       " sich die Hinterkante herausnehmen liesse")
        raise GeometryError(
            f"{item.element.name}: Ober- und Unterseite kreuzen sich bei "
            f"{stelle * 100:.0f} % der Sehne um "
            f"{abs(duennste) * item.element.chord_mm:.2f} mm" + hinweis)

    if panels_per_side is not None and panels_per_side + 1 < len(x):
        x_new = geometry.cosine_spacing(int(panels_per_side) + 1)
        y_upper = np.interp(x_new, x, y_upper)
        y_lower = np.interp(x_new, x, y_lower)
        x = x_new

    chord_vector = item.trailing_edge - item.leading_edge
    chord = float(np.linalg.norm(chord_vector))
    turn = float(np.degrees(np.arctan2(chord_vector[1], chord_vector[0])))

    upper = np.column_stack([x, y_upper]) * chord
    lower = np.column_stack([x, y_lower]) * chord

    # Hinterkante oben -> Nase (Oberseite rueckwaerts), dann Nase -> Hinterkante
    # unten. Der Nasenpunkt kommt nur einmal vor, der Hinterkantenpunkt unten
    # faellt bei geschlossener Hinterkante mit dem ersten Knoten zusammen.
    nodes = np.vstack([upper[::-1], lower[1:-1] if close_te else lower[1:]])
    nodes = geometry.rotate(nodes, turn) + item.leading_edge
    return _drop_duplicates(nodes)


def _drop_duplicates(nodes: np.ndarray, tolerance: float = 1e-9) -> np.ndarray:
    """Entfernt aufeinanderfolgende Punkte, die praktisch aufeinander liegen.

    Ohne das entstuenden Panels der Laenge null - und damit Division durch null.
    """
    keep = [0]
    for i in range(1, len(nodes)):
        if np.linalg.norm(nodes[i] - nodes[keep[-1]]) > tolerance:
            keep.append(i)
    if np.linalg.norm(nodes[keep[-1]] - nodes[keep[0]]) <= tolerance:
        keep.pop()
    return nodes[keep]


@dataclass
class _Geometry:
    """Panelgeometrie eines Koerpers: Knoten, Mittelpunkte, Normalen."""

    x0: np.ndarray
    y0: np.ndarray
    cos: np.ndarray
    sin: np.ndarray
    length: np.ndarray
    xm: np.ndarray
    ym: np.ndarray
    nx: np.ndarray
    ny: np.ndarray
    tx: np.ndarray
    ty: np.ndarray


def _panel_geometry(nodes: np.ndarray) -> _Geometry:
    """Zerlegt einen geschlossenen Knotenzug in Panels.

    Der Umlauf wird auf mathematisch positiv (gegen den Uhrzeigersinn)
    gebracht. Nur dann zeigt die Normale (dy, -dx) nach aussen, und nur dann
    stimmen die Vorzeichen von Druck und Kraft.
    """
    nodes = np.asarray(nodes, dtype=float)
    x, y = nodes[:, 0], nodes[:, 1]
    area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    if area < 0.0:
        nodes = nodes[::-1]
        # Nach dem Umdrehen liegt der Hinterkantenknoten am Ende statt am
        # Anfang - eine Stelle weiterrollen bringt ihn zurueck nach vorn.
        nodes = np.roll(nodes, 1, axis=0)
        x, y = nodes[:, 0], nodes[:, 1]

    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    dx, dy = x1 - x, y1 - y
    length = np.hypot(dx, dy)
    cos_p, sin_p = dx / length, dy / length
    return _Geometry(
        x0=x, y0=y, cos=cos_p, sin=sin_p, length=length,
        xm=0.5 * (x + x1), ym=0.5 * (y + y1),
        nx=sin_p, ny=-cos_p,      # aussen zeigende Normale bei positivem Umlauf
        tx=cos_p, ty=sin_p,       # Tangente in Umlaufrichtung
    )


# ----------------------------------------------------------------------
# Einflusskoeffizienten
# ----------------------------------------------------------------------


def _influence(px: np.ndarray, py: np.ndarray, geo: _Geometry,
               mirrored: bool = False) -> tuple[np.ndarray, ...]:
    """Geschwindigkeit, die jedes Panel mit Staerke 1 an jedem Punkt erzeugt.

    Rueckgabe: vier Matrizen (M x N) - x- und y-Anteil einer Quellbelegung,
    x- und y-Anteil einer Wirbelbelegung.

    mirrored=True spiegelt die Panels am Boden (y = 0). Die Spiegelquelle hat
    dieselbe Staerke, der Spiegelwirbel die entgegengesetzte - das Vorzeichen
    dreht der Aufrufer.
    """
    x0, y0 = geo.x0, geo.y0
    cos_p, sin_p = geo.cos, geo.sin
    if mirrored:
        y0 = -y0
        sin_p = -sin_p

    dx = px[:, None] - x0[None, :]
    dy = py[:, None] - y0[None, :]
    # In das Bezugssystem des jeweiligen Panels drehen.
    xl = dx * cos_p[None, :] + dy * sin_p[None, :]
    yl = -dx * sin_p[None, :] + dy * cos_p[None, :]
    xl_end = xl - geo.length[None, :]

    r1_sq = xl * xl + yl * yl
    r2_sq = xl_end * xl_end + yl * yl

    # Quellbelegung im Panelsystem
    u_source = 0.25 / np.pi * np.log(np.maximum(r1_sq, TINY) / np.maximum(r2_sq, TINY))
    v_source = (np.arctan2(yl, xl_end) - np.arctan2(yl, xl)) / TWO_PI

    # Das Wirbelfeld ist das um 90 Grad gedrehte Quellfeld.
    u_vortex, v_vortex = -v_source, u_source

    def to_global(u, v):
        return (u * cos_p[None, :] - v * sin_p[None, :],
                u * sin_p[None, :] + v * cos_p[None, :])

    sx, sy = to_global(u_source, v_source)
    wx, wy = to_global(u_vortex, v_vortex)
    return sx, sy, wx, wy


# ----------------------------------------------------------------------
# Loesung
# ----------------------------------------------------------------------


def solve_bodies(bodies: list[np.ndarray], ground: bool = True,
                 v_inf: tuple[float, float] = (1.0, 0.0)) -> dict:
    """Kern des Verfahrens: loest das Gleichungssystem fuer beliebige Koerper.

    bodies ist eine Liste geschlossener Knotenzuege (siehe contour_for_panels).
    Rueckgabe: Panelgeometrie, Geschwindigkeiten und cp je Panel.
    """
    geos = [_panel_geometry(nodes) for nodes in bodies]
    counts = [len(g.length) for g in geos]
    offsets = np.cumsum([0] + counts)
    n_panels = int(offsets[-1])
    n_bodies = len(geos)

    xm = np.concatenate([g.xm for g in geos])
    ym = np.concatenate([g.ym for g in geos])
    nx = np.concatenate([g.nx for g in geos])
    ny = np.concatenate([g.ny for g in geos])
    tx = np.concatenate([g.tx for g in geos])
    ty = np.concatenate([g.ty for g in geos])

    source_x = np.zeros((n_panels, n_panels))
    source_y = np.zeros((n_panels, n_panels))
    vortex_x = np.zeros((n_panels, n_bodies))
    vortex_y = np.zeros((n_panels, n_bodies))

    for b, geo in enumerate(geos):
        columns = slice(offsets[b], offsets[b + 1])

        sx, sy, wx, wy = _influence(xm, ym, geo, mirrored=False)

        # Selbsteinfluss: Der Aufpunkt liegt genau auf dem Panel, ausgewertet
        # wird von aussen. Eine Quelle schiebt dort mit halber Staerke nach
        # aussen, ein Wirbel mit halber Staerke laengs der Kontur.
        diagonal = np.arange(counts[b])
        rows = offsets[b] + diagonal
        sx[rows, diagonal] = 0.5 * geo.nx[diagonal]
        sy[rows, diagonal] = 0.5 * geo.ny[diagonal]
        wx[rows, diagonal] = 0.5 * geo.tx[diagonal]
        wy[rows, diagonal] = 0.5 * geo.ty[diagonal]

        source_x[:, columns] = sx
        source_y[:, columns] = sy
        vortex_x[:, b] = wx.sum(axis=1)
        vortex_y[:, b] = wy.sum(axis=1)

        if ground:
            sxm, sym, wxm, wym = _influence(xm, ym, geo, mirrored=True)
            source_x[:, columns] += sxm
            source_y[:, columns] += sym
            vortex_x[:, b] -= wxm.sum(axis=1)   # Spiegelwirbel dreht das Vorzeichen
            vortex_y[:, b] -= wym.sum(axis=1)

    # --- Gleichungssystem aufstellen ---------------------------------------
    size = n_panels + n_bodies
    matrix = np.zeros((size, size))
    right = np.zeros(size)

    # 1) Kein Durchfluss durch die Oberflaeche.
    matrix[:n_panels, :n_panels] = source_x * nx[:, None] + source_y * ny[:, None]
    matrix[:n_panels, n_panels:] = vortex_x * nx[:, None] + vortex_y * ny[:, None]
    right[:n_panels] = -(v_inf[0] * nx + v_inf[1] * ny)

    # 2) Kutta-Bedingung je Koerper: die Stroemung verlaesst die Hinterkante
    #    oben und unten gleich schnell. In Umlaufrichtung gezaehlt heisst das,
    #    dass sich die Tangentialgeschwindigkeiten der beiden Panels an der
    #    Hinterkante aufheben.
    for b in range(n_bodies):
        first = offsets[b]
        last = offsets[b + 1] - 1
        row = n_panels + b
        for panel in (first, last):
            matrix[row, :n_panels] += source_x[panel] * tx[panel] + source_y[panel] * ty[panel]
            matrix[row, n_panels:] += vortex_x[panel] * tx[panel] + vortex_y[panel] * ty[panel]
            right[row] -= v_inf[0] * tx[panel] + v_inf[1] * ty[panel]

    solution = np.linalg.solve(matrix, right)
    q = solution[:n_panels]
    gamma = solution[n_panels:]

    # --- Geschwindigkeit und Druck auf der Oberflaeche ---------------------
    vx = v_inf[0] + source_x @ q + vortex_x @ gamma
    vy = v_inf[1] + source_y @ q + vortex_y @ gamma

    speed_ref = float(np.hypot(*v_inf))
    speed = np.hypot(vx, vy) / speed_ref
    cp = 1.0 - speed**2
    residual = float(np.max(np.abs(vx * nx + vy * ny))) / speed_ref

    return {
        "geos": geos, "offsets": offsets, "counts": counts,
        "cp": cp, "speed": speed, "gamma": gamma,
        "xm": xm, "ym": ym, "nx": nx, "ny": ny,
        "residual": residual, "v_inf": np.array(v_inf, dtype=float),
    }


def solve(placed: list[PlacedElement], ground: bool = True,
          panels_per_side: int | None = None, close_te: bool = True,
          c_ref_mm: float | None = None) -> AeroResult:
    """Rechnet die Umstroemung einer fertig zusammengebauten Anordnung.

    panels_per_side steuert die Feinheit: None nimmt die volle Aufloesung der
    Kontur (genau, aber langsamer), 60 bis 80 reichen fuer die Live-Ansicht.
    """
    if not placed:
        return AeroResult(bodies=[])

    started = time.perf_counter()
    node_sets = [contour_for_panels(item, panels_per_side, close_te) for item in placed]

    # Beruehren oder durchdringen sich zwei Elemente, gibt es zwischen ihnen
    # keinen Stroemungsraum mehr. Auch das muss auffallen, statt eine Zahl zu
    # liefern.
    for a in range(len(node_sets)):
        for b in range(a + 1, len(node_sets)):
            erste, zweite = node_sets[a][::4], node_sets[b][::4]
            abstand = float(np.min(np.linalg.norm(
                erste[:, None, :] - zweite[None, :, :], axis=2)))
            if abstand < 1e-3:
                raise GeometryError(
                    f"{placed[a].element.name} und {placed[b].element.name} "
                    "durchdringen sich")

    data = solve_bodies(node_sets, ground=ground)

    geos, offsets = data["geos"], data["offsets"]
    cp, speed = data["cp"], data["speed"]

    if c_ref_mm is None:
        all_x = np.concatenate([nodes[:, 0] for nodes in node_sets])
        c_ref_mm = float(all_x.max() - all_x.min())
    c_ref_mm = max(float(c_ref_mm), 1e-9)

    bodies: list[BodyResult] = []
    force = np.zeros(2)
    moment_x = 0.0

    for b, (geo, item) in enumerate(zip(geos, placed)):
        piece = slice(offsets[b], offsets[b + 1])
        cp_b = cp[piece]
        # Druckkraft je Panel: p wirkt entgegen der aeusseren Normalen.
        fx = -cp_b * geo.nx * geo.length
        fy = -cp_b * geo.ny * geo.length
        body_force = np.array([fx.sum(), fy.sum()])
        force += body_force
        moment_x += float(np.sum(geo.xm * fy))

        bodies.append(BodyResult(
            index=item.index,
            name=item.element.name,
            points=np.column_stack([geo.xm, geo.ym]),
            cp=cp_b,
            speed=speed[piece],
            upper=geo.ny > 0.0,
            cl=float(body_force[1] / c_ref_mm),
            cd=float(body_force[0] / c_ref_mm),
            circulation=float(data["gamma"][b] * geo.length.sum()),
        ))

    lift = float(force[1])
    centre = float(moment_x / lift) if abs(lift) > 1e-9 else float("nan")

    return AeroResult(
        bodies=bodies,
        cl=lift / c_ref_mm,
        cd_druck=float(force[0] / c_ref_mm),
        c_ref_mm=c_ref_mm,
        druckpunkt_mm=centre,
        bodeneffekt=ground,
        panels=int(offsets[-1]),
        rechenzeit_ms=(time.perf_counter() - started) * 1000.0,
        residuum=data["residual"],
    )


# ----------------------------------------------------------------------
# Pruefgeometrie
# ----------------------------------------------------------------------


def naca4(code: str, n: int = 160, chord: float = 1.0, angle_deg: float = 0.0,
          origin: tuple[float, float] = (0.0, 0.0), close_te: bool = True) -> np.ndarray:
    """Vierstelliges NACA-Profil als Knotenzug - zum Pruefen des Verfahrens.

    Reihenfolge wie bei contour_for_panels: Hinterkante -> oben -> Nase ->
    unten. Der Winkel dreht die Nase nach oben (positiver Anstellwinkel).
    """
    m = int(code[0]) / 100.0
    p = int(code[1]) / 10.0
    t = int(code[2:]) / 100.0

    beta = np.linspace(0.0, np.pi, n)
    x = 0.5 * (1.0 - np.cos(beta))

    a4 = -0.1036 if close_te else -0.1015
    half = 5.0 * t * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2
                      + 0.2843 * x**3 + a4 * x**4)

    if m > 0.0 and p > 0.0:
        front = x < p
        camber = np.where(front,
                          m / p**2 * (2 * p * x - x**2),
                          m / (1 - p)**2 * ((1 - 2 * p) + 2 * p * x - x**2))
        slope = np.where(front,
                         2 * m / p**2 * (p - x),
                         2 * m / (1 - p)**2 * (p - x))
    else:
        camber = np.zeros_like(x)
        slope = np.zeros_like(x)

    theta = np.arctan(slope)
    upper = np.column_stack([x - half * np.sin(theta), camber + half * np.cos(theta)])
    lower = np.column_stack([x + half * np.sin(theta), camber - half * np.cos(theta)])

    nodes = np.vstack([upper[::-1], lower[1:-1] if close_te else lower[1:]])
    nodes = nodes * chord
    nodes = geometry.rotate(nodes, -float(angle_deg)) + np.asarray(origin, dtype=float)
    return _drop_duplicates(nodes)
