"""
Geometrische Aufbereitung der Profile.

Damit die spaetere Parametrisierung ("Profil-DNA") funktioniert, muss jedes
Profil durch gleich viele, einander entsprechende Zahlen beschrieben werden.
Dieses Modul erledigt das in drei Schritten:

  1. Normalisieren  - Nase in den Ursprung, Sehne auf Laenge 1 und waagerecht.
  2. Neuabtasten    - Ober- und Unterseite an denselben x-Stellen auswerten.
                      Die Stellen sind cosinus-verteilt: dicht an Nase und
                      Hinterkante, wo sich die Kontur stark kruemmt.
  3. Pruefen        - unbrauchbare oder fehlerhafte Profile aussortieren.

Ergebnis je Profil: ein Vektor aus 2*n Zahlen (n y-Werte oben, n y-Werte unten).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import PchipInterpolator


@dataclass
class ProcessedAirfoil:
    """Ein normalisiertes, neu abgetastetes Profil."""

    name: str
    source_file: str
    x: np.ndarray  # (n,) gemeinsame x-Stuetzstellen, 0 = Nase, 1 = Hinterkante
    y_upper: np.ndarray  # (n,)
    y_lower: np.ndarray  # (n,)

    @property
    def vector(self) -> np.ndarray:
        """Das Profil als ein einziger Zahlenvektor - Eingang fuer die PCA."""
        return np.concatenate([self.y_upper, self.y_lower])

    @property
    def thickness(self) -> np.ndarray:
        return self.y_upper - self.y_lower

    @property
    def camber(self) -> np.ndarray:
        return 0.5 * (self.y_upper + self.y_lower)

    @property
    def max_thickness(self) -> float:
        return float(self.thickness.max())

    @property
    def max_camber(self) -> float:
        c = self.camber
        return float(c[np.argmax(np.abs(c))])

    @property
    def te_thickness(self) -> float:
        """Dicke der Hinterkante (Anteil der Sehnenlaenge)."""
        return float(self.y_upper[-1] - self.y_lower[-1])

    def with_te_thickness(self, target: float, exponent: float = 2.0) -> "ProcessedAirfoil":
        """Neues Profil mit vorgegebener Hinterkantendicke."""
        y_upper, y_lower = apply_te_thickness(
            self.x, self.y_upper, self.y_lower, target, exponent
        )
        return ProcessedAirfoil(
            name=self.name,
            source_file=self.source_file,
            x=self.x,
            y_upper=y_upper,
            y_lower=y_lower,
        )

    def to_selig(self) -> np.ndarray:
        """Zurueck in die durchgehende Selig-Reihenfolge (fuer .dat-Export)."""
        upper = np.column_stack([self.x, self.y_upper])[::-1]  # HK -> Nase
        lower = np.column_stack([self.x, self.y_lower])[1:]  # Nase -> HK
        return np.vstack([upper, lower])


class GeometryError(Exception):
    """Profil ist geometrisch unbrauchbar."""


def cosine_spacing(n: int) -> np.ndarray:
    """n Stuetzstellen von 0 bis 1, dichter an den Raendern."""
    beta = np.linspace(0.0, np.pi, n)
    return 0.5 * (1.0 - np.cos(beta))


def _dedupe(xy: np.ndarray, tol: float = 1e-10) -> np.ndarray:
    """Entfernt aufeinanderfolgende doppelte Punkte."""
    keep = np.ones(len(xy), dtype=bool)
    keep[1:] = np.any(np.abs(np.diff(xy, axis=0)) > tol, axis=1)
    return xy[keep]


def normalize(xy: np.ndarray) -> np.ndarray:
    """Nase in den Ursprung, Sehne waagerecht und auf Laenge 1 skaliert.

    Die Nase wird als der Punkt mit dem groessten Abstand zur Hinterkante
    bestimmt - das ist robuster als einfach das Minimum von x zu nehmen.
    """
    xy = _dedupe(np.asarray(xy, dtype=float))
    if len(xy) < 10:
        raise GeometryError("Zu wenige Punkte nach Bereinigung")

    trailing_edge = 0.5 * (xy[0] + xy[-1])
    distances = np.linalg.norm(xy - trailing_edge, axis=1)
    le_index = int(np.argmax(distances))
    leading_edge = xy[le_index]

    chord_vector = trailing_edge - leading_edge
    chord = float(np.linalg.norm(chord_vector))
    if chord < 1e-9:
        raise GeometryError("Sehnenlaenge ist null")

    angle = -np.arctan2(chord_vector[1], chord_vector[0])
    rotation = np.array(
        [[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]]
    )
    return (xy - leading_edge) @ rotation.T / chord


def split_surfaces(xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Trennt ein normalisiertes Selig-Profil in Ober- und Unterseite.

    Beide Seiten werden von der Nase zur Hinterkante zurueckgegeben.
    """
    le_index = int(np.argmin(xy[:, 0]))
    upper = xy[: le_index + 1][::-1]  # war HK -> Nase, jetzt Nase -> HK
    lower = xy[le_index:]  # bereits Nase -> HK

    if len(upper) < 4 or len(lower) < 4:
        raise GeometryError("Eine der beiden Profilseiten hat zu wenige Punkte")

    if np.mean(upper[:, 1]) < np.mean(lower[:, 1]):
        upper, lower = lower, upper
    return upper, lower


def _resample_surface(surface: np.ndarray, x_new: np.ndarray) -> np.ndarray:
    """Wertet eine Profilseite an neuen x-Stellen aus.

    PCHIP-Interpolation, weil sie im Gegensatz zu kubischen Splines nicht
    ueberschwingt und damit keine kuenstlichen Wellen in die Kontur bringt.
    """
    x = surface[:, 0].copy()
    y = surface[:, 1]

    # x muss streng monoton steigen. An der Nase laufen manche Profile ein
    # kleines Stueck zurueck - diese Punkte werden angeglichen.
    x = np.maximum.accumulate(x)
    unique_x, unique_idx = np.unique(x, return_index=True)
    if len(unique_x) < 4:
        raise GeometryError("Zu wenige eindeutige x-Werte auf einer Profilseite")

    interpolator = PchipInterpolator(unique_x, y[unique_idx], extrapolate=True)
    return interpolator(np.clip(x_new, unique_x[0], unique_x[-1]))


def process(
    coords: np.ndarray, name: str, source_file: str, n_points: int = 100
) -> ProcessedAirfoil:
    """Kompletter Ablauf: normalisieren, trennen, neu abtasten."""
    normalized = normalize(coords)
    upper, lower = split_surfaces(normalized)
    x_new = cosine_spacing(n_points)

    y_upper = _resample_surface(upper, x_new)
    y_lower = _resample_surface(lower, x_new)

    # Nase ist per Definition der Ursprung.
    y_upper[0] = 0.0
    y_lower[0] = 0.0

    return ProcessedAirfoil(
        name=name,
        source_file=source_file,
        x=x_new,
        y_upper=y_upper,
        y_lower=y_lower,
    )


def validate(
    airfoil: ProcessedAirfoil,
    min_thickness: float = 0.004,
    max_thickness: float = 0.45,
    max_ordinate: float = 0.45,
    thickness_tolerance: float = 2e-3,
) -> None:
    """Prueft ein aufbereitetes Profil und wirft bei Problemen GeometryError.

    Aussortiert werden unter anderem gekreuzte Konturen (Unterseite liegt ueber
    der Oberseite), unrealistisch duenne oder dicke Profile und Dateien, die
    in Wahrheit gar kein Fluegelprofil enthalten.
    """
    if not np.all(np.isfinite(airfoil.vector)):
        raise GeometryError("Profil enthaelt ungueltige Zahlenwerte")

    thickness = airfoil.thickness
    if np.min(thickness) < -thickness_tolerance:
        raise GeometryError("Ober- und Unterseite ueberschneiden sich")

    t_max = float(thickness.max())
    if t_max < min_thickness:
        raise GeometryError(f"Profil zu duenn (Dicke {t_max:.4f})")
    if t_max > max_thickness:
        raise GeometryError(f"Profil zu dick (Dicke {t_max:.4f})")

    if np.max(np.abs(airfoil.vector)) > max_ordinate:
        raise GeometryError("Unrealistisch grosse y-Werte")

    # Die dickste Stelle sollte im vorderen Bereich liegen; liegt sie ganz
    # hinten, ist die Datei meist fehlerhaft oder gar kein Profil.
    x_at_max = float(airfoil.x[int(np.argmax(thickness))])
    if x_at_max > 0.85:
        raise GeometryError("Dickenmaximum unplausibel weit hinten")


def apply_te_thickness(
    x: np.ndarray,
    y_upper: np.ndarray,
    y_lower: np.ndarray,
    target: float,
    exponent: float = 2.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Setzt die Hinterkantendicke auf einen vorgegebenen Wert.

    Die Aenderung wird ueber die Verteilungsfunktion x^exponent eingebracht:
    an der Nase null, zur Hinterkante hin voll wirksam. Mit exponent = 2 bleibt
    die vordere Profilhaelfte praktisch unveraendert, sodass der Regler wirklich
    nur die Hinterkante oeffnet und schliesst und nicht die ganze Form verzieht.

    Aerodynamisch ist eine scharfe Hinterkante ideal, fertigungstechnisch aber
    nicht herstellbar - ein CFK-Laminat braucht dort eine Mindestdicke. Genau
    diesen Kompromiss macht der Parameter steuerbar.
    """
    delta = float(target) - (float(y_upper[-1]) - float(y_lower[-1]))
    shape = np.power(np.clip(x, 0.0, 1.0), exponent)
    return y_upper + 0.5 * delta * shape, y_lower - 0.5 * delta * shape


def leading_edge_radius(airfoil: "ProcessedAirfoil", x_max: float = 0.5) -> float:
    """Nasenradius (Anteil der Sehnenlaenge).

    Direkt aus den ersten Punkten einen Kreis anzupassen geht schief, weil die
    Nase gar kein Kreisbogen ist. Nahe der Nase verhaelt sich die Halbdicke wie
    a*sqrt(x); daraus folgt fuer den Kruemmungsradius an der Nase r = a^2 / 2.

    Der Vorfaktor a wird deshalb aus einer Anpassung der Form
        Halbdicke = a*sqrt(x) + b*x + c*x^2 + d*x^3
    ueber die vordere Profilhaelfte gewonnen. Genau so ist auch die
    NACA-Dickenverteilung aufgebaut, weshalb NACA-Profile damit exakt
    getroffen werden (Sollwert r = 1.1019 * t^2).

    Hinweis: Bei Dateien mit wenigen Punkten an der Nase faellt der Wert zu
    klein aus - dann gibt die hinterlegte Kontur den Radius schlicht nicht her.
    """
    mask = (airfoil.x > 0.0) & (airfoil.x <= x_max)
    if np.count_nonzero(mask) < 6:
        return 0.0
    x = airfoil.x[mask]
    half_thickness = 0.5 * (airfoil.y_upper[mask] - airfoil.y_lower[mask])
    basis = np.column_stack([np.sqrt(x), x, x**2, x**3])
    a = float(np.linalg.lstsq(basis, half_thickness, rcond=None)[0][0])
    return 0.5 * a * a


def nasenradius_lokal(airfoil: "ProcessedAirfoil", fenster: float) -> float:
    """Radius des Kreises, der am besten durch die Punkte bis fenster (Anteil
    der Sehne) hinter der Nase passt - beide Seiten (Kasa-Anpassung).

    Ergaenzt leading_edge_radius: Die Anpassung ueber die vordere
    Profilhaelfte trifft NACA-Nasen genau, uebersieht aber eine oertlich
    spitze Nase. Mit fenster = halber Sollradius misst diese Funktion, was
    eine Radiuslehre an der Nase sieht (NACA 0012: etwa 10 % mehr als der
    Kruemmungsradius, weil die Kruemmung nach hinten abnimmt)."""
    x = np.asarray(airfoil.x, dtype=float)
    m = x <= float(fenster)
    if np.count_nonzero(m) < 3:
        m = np.zeros(len(x), dtype=bool)
        m[:3] = True
    punkte = np.vstack([np.column_stack([x[m], airfoil.y_upper[m]]),
                        np.column_stack([x[m][1:], airfoil.y_lower[m][1:]])])
    a = np.column_stack([2.0 * punkte[:, 0], 2.0 * punkte[:, 1], np.ones(len(punkte))])
    loesung = np.linalg.lstsq(a, (punkte ** 2).sum(axis=1), rcond=None)[0]
    return float(np.sqrt(max(loesung[2] + loesung[0] ** 2 + loesung[1] ** 2, 0.0)))


def nasenradius(airfoil: "ProcessedAirfoil", r_soll: float) -> float:
    """V12: der kleinere von leading_edge_radius und nasenradius_lokal
    (Fenster r_soll/2) - beides als Anteil der Sehne."""
    return min(leading_edge_radius(airfoil), nasenradius_lokal(airfoil, 0.5 * float(r_soll)))


def nase_mindestradius(airfoil: "ProcessedAirfoil", r_min: float,
                       x_bereich: float = 0.1) -> "ProcessedAirfoil":
    """Profil mit einem Nasenradius von mindestens r_min (Anteil der Sehne).

    V12 (T 2.4.1, Entscheidung Marco 23.11.2026): Die Vorderkante des
    vordersten Elements braucht mindestens 3 mm Radius. Ist die Nase
    schaerfer, wird nur sie aufgedickt - symmetrisch zur Skelettlinie mit
    dA*sqrt(x)*(1 - x/x_bereich)^2. Das ist die Form, in der die Halbdicke an
    der Nase waechst (siehe leading_edge_radius: r = a^2/2); hinter
    x_bereich (10 % der Sehne) bleibt das Profil unveraendert, und der
    Uebergang ist knickfrei. Gemessen wird mit nasenradius (Anpassung und
    oertlicher Kreis, der kleinere zaehlt); nachgeregelt, bis er reicht.
    """
    r_min = float(r_min)
    r = nasenradius(airfoil, r_min) if r_min > 0.0 else 0.0
    if r_min <= 0.0 or r >= r_min:
        return airfoil
    x = np.asarray(airfoil.x, dtype=float)
    form = np.where(x < x_bereich, np.sqrt(np.clip(x, 0.0, None)) * (1.0 - x / x_bereich) ** 2, 0.0)
    y_u, y_l = np.array(airfoil.y_upper, dtype=float), np.array(airfoil.y_lower, dtype=float)
    ergebnis = airfoil
    zusatz = max(np.sqrt(2.0 * r_min) - np.sqrt(2.0 * max(r, 0.0)), 1e-4)
    for _ in range(20):
        ergebnis = ProcessedAirfoil(name=airfoil.name, source_file=airfoil.source_file, x=x,
                                    y_upper=y_u + zusatz * form, y_lower=y_l - zusatz * form)
        r_neu = nasenradius(ergebnis, r_min)
        if r_neu >= r_min * (1.0 + 1e-3):
            break
        zusatz *= max(np.sqrt(r_min / max(r_neu, 1e-9)), 1.02) * 1.01
    return ergebnis


def rotate(points: np.ndarray, angle_deg: float, origin: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Dreht Punkte um einen Drehpunkt; positiver Winkel dreht gegen den Uhrzeigersinn."""
    angle = np.radians(angle_deg)
    c, s = np.cos(angle), np.sin(angle)
    matrix = np.array([[c, -s], [s, c]])
    origin_array = np.asarray(origin, dtype=float)
    return (np.asarray(points, dtype=float) - origin_array) @ matrix.T + origin_array


def curvature(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Kruemmung einer Profilseite: k = y'' / (1 + y'^2)^(3/2).

    Die Kruemmung ist das strengere Glattheitsmass: Eine Kontur kann stetig
    und knickfrei sein und trotzdem eine wellige Kruemmung haben. Weil der
    Druckverlauf eng mit der Kruemmung zusammenhaengt, sind solche Wellen
    aerodynamisch unerwuenscht.
    """
    dy = np.gradient(y, x)
    ddy = np.gradient(dy, x)
    return ddy / (1.0 + dy**2) ** 1.5


def waviness(
    x: np.ndarray, y: np.ndarray, x_min: float = 0.02, x_max: float = 0.98
) -> int:
    """Anzahl Vorzeichenwechsel der Kruemmung - Mass fuer Welligkeit.

    Ein sauber entworfenes Profil kommt auf der Oberseite mit 0 bis 2
    Wechseln aus. Deutlich hoehere Werte deuten auf Digitalisierungsrauschen
    oder eine unsaubere Erzeugung hin.

    Nase und Hinterkante werden ausgeklammert: Dort liegen die Stuetzstellen
    durch die Cosinus-Verteilung so dicht, dass die numerische Ableitung
    kleinste Zahlenfehler stark verstaerkt - das waere ein Messartefakt und
    keine echte Welligkeit der Kontur.
    """
    mask = (x >= x_min) & (x <= x_max)
    k = curvature(x, y)[mask]
    return int(np.sum(np.diff(np.sign(k)) != 0))


def is_valid(airfoil: ProcessedAirfoil, **kwargs) -> tuple[bool, str]:
    """Wie validate, wirft aber keinen Fehler.

    Wird bei der Erzeugung neuer Profile gebraucht: Der Optimierer probiert
    auch Parameterkombinationen aus, die keine sinnvolle Geometrie ergeben.
    Solche Vorschlaege muessen erkannt und verworfen werden, bevor sie an
    einen Stroemungsloeser gehen.
    """
    try:
        validate(airfoil, **kwargs)
    except GeometryError as exc:
        return False, str(exc)
    return True, ""


def from_vector(vector: np.ndarray, x: np.ndarray, name: str = "generiert") -> ProcessedAirfoil:
    """Baut aus einem Zahlenvektor wieder ein Profil - Umkehrung von .vector."""
    n = len(x)
    if len(vector) != 2 * n:
        raise GeometryError(f"Vektorlaenge {len(vector)} passt nicht zu {n} Stuetzstellen")
    return ProcessedAirfoil(
        name=name,
        source_file="",
        x=x,
        y_upper=np.asarray(vector[:n], dtype=float),
        y_lower=np.asarray(vector[n:], dtype=float),
    )
