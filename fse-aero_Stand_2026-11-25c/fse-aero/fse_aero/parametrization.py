"""
Profil-DNA: Dimensionsreduktion der Profilgeometrie.

Das ist der Kern des Ansatzes aus dem Porsche-Artikel. Ein Profil besteht
zunaechst aus sehr vielen Zahlen (bei 100 Stuetzstellen je Seite sind es 200).
Die allermeisten Kombinationen dieser 200 Zahlen ergeben aber gar kein
sinnvolles Fluegelprofil - echte Profile liegen alle dicht beieinander in einem
sehr viel kleineren Unterraum.

Die Hauptkomponentenanalyse (PCA) findet genau diesen Unterraum. Sie lernt aus
der Datenbank eine Handvoll "Grundformen" (Moden). Jedes Profil ist dann
naeherungsweise:

    Profil = Mittelwertprofil + a1*Mode1 + a2*Mode2 + ... + an*Moden

Damit beschreiben wenige Zahlen (a1...an) ein komplettes Profil - und
umgekehrt erzeugt jede Wahl dieser Zahlen ein neues, plausibles Profil.
Genau diese wenigen Zahlen sind spaeter die Stellschrauben der Optimierung.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import geometry
from .dataset import Dataset


@dataclass
class ProfileDNA:
    """Gelerntes Parametrisierungsmodell."""

    x: np.ndarray  # (n,) Stuetzstellen
    mean: np.ndarray  # (2n,) Mittelwertprofil
    modes: np.ndarray  # (k, 2n) Grundformen
    explained_variance_ratio: np.ndarray  # (k,) Varianzanteil je Mode
    latent_bounds: np.ndarray  # (k, 2) sinnvoller Wertebereich je Parameter
    latent_std: np.ndarray  # (k,) Streuung je Parameter in der Datenbank
    n_training_airfoils: int
    te_bounds: np.ndarray  # (2,) Wertebereich der Hinterkantendicke
    te_default: float  # typische Hinterkantendicke (Median der Datenbank)
    latent_limits: np.ndarray  # (k, 2) voller Wertebereich aller Trainingsprofile

    # Unterschied der beiden Bereiche:
    #   latent_bounds  = 2-/98-Perzentil, fuer zufaelliges Erzeugen und Suche.
    #                    Haelt den Suchraum frei von Ausreissern.
    #   latent_limits  = echtes Minimum/Maximum der Datenbank, fuer Regler.
    #                    Nur so laesst sich JEDES vorhandene Profil exakt
    #                    einstellen, ohne dass ein Regler den Wert beschneidet.

    @property
    def n_modes(self) -> int:
        return len(self.modes)

    @property
    def n_parameters(self) -> int:
        """Gesamtzahl der Stellschrauben: Formparameter plus Hinterkantendicke."""
        return self.n_modes + 1

    @property
    def parameter_names(self) -> list[str]:
        base = [
            "Profildicke",
            "Woelbung",
            "Lage der dicksten Stelle",
            "Woelbungsverteilung vorn/hinten",
            "Nasen- und Hinterkantenform",
        ]
        names = [base[i] if i < len(base) else "Feinform" for i in range(self.n_modes)]
        return names + ["Hinterkantendicke"]

    @property
    def n_points(self) -> int:
        return len(self.x)

    @property
    def cumulative_variance(self) -> np.ndarray:
        return np.cumsum(self.explained_variance_ratio)

    # ------------------------------------------------------------------
    # Hin und zurueck zwischen Profil und Parametern
    # ------------------------------------------------------------------

    def encode(self, vector: np.ndarray) -> np.ndarray:
        """Profil -> Parameter (die 'DNA' eines vorhandenen Profils)."""
        return self.modes @ (np.asarray(vector, dtype=float) - self.mean)

    def decode(self, latent: np.ndarray) -> np.ndarray:
        """Parameter -> Profil (erzeugt neue Geometrie)."""
        latent = np.asarray(latent, dtype=float)
        if len(latent) > self.n_modes:
            raise ValueError(
                f"{len(latent)} Parameter uebergeben, Modell kennt nur {self.n_modes}"
            )
        # Weniger Parameter als Moden sind erlaubt - der Rest bleibt null.
        padded = np.zeros(self.n_modes)
        padded[: len(latent)] = latent
        return self.mean + padded @ self.modes

    def decode_airfoil(self, latent: np.ndarray, name: str = "generiert") -> geometry.ProcessedAirfoil:
        """Wie decode, liefert aber direkt ein fertiges Profilobjekt."""
        return geometry.from_vector(self.decode(latent), self.x, name=name)

    def reconstruct(self, vector: np.ndarray) -> np.ndarray:
        """Profil komprimieren und wieder entpacken - zeigt den Informationsverlust."""
        return self.decode(self.encode(vector))

    # ------------------------------------------------------------------
    # Vollstaendiger Parametersatz: Form + Hinterkantendicke
    # ------------------------------------------------------------------

    def split_parameters(self, params: np.ndarray) -> tuple[np.ndarray, float]:
        """Zerlegt einen Parametersatz in Formparameter und Hinterkantendicke.

        Akzeptiert n_modes Werte (Hinterkantendicke = Standardwert) oder
        n_modes + 1 Werte (letzter Wert ist die Hinterkantendicke).
        """
        p = np.asarray(params, dtype=float).ravel()
        if len(p) == self.n_modes:
            return p, self.te_default
        if len(p) == self.n_parameters:
            return p[:-1], float(p[-1])
        raise ValueError(
            f"{len(p)} Parameter uebergeben, erwartet werden "
            f"{self.n_modes} oder {self.n_parameters}"
        )

    def profile(self, params: np.ndarray, name: str = "generiert") -> geometry.ProcessedAirfoil:
        """Vollstaendiger Parametersatz -> fertiges Profil."""
        latent, te = self.split_parameters(params)
        return self.decode_airfoil(latent, name=name).with_te_thickness(te)

    def parameters_of(self, vector: np.ndarray, te: float) -> np.ndarray:
        """Profil (geschlossene Form + Hinterkantendicke) -> Parametersatz."""
        return np.concatenate([self.encode(vector), [float(te)]])

    # ------------------------------------------------------------------
    # Bewertung und Erzeugung
    # ------------------------------------------------------------------

    def reconstruction_errors(self, vectors: np.ndarray) -> np.ndarray:
        """Groesste Abweichung je Profil, in Prozent der Sehnenlaenge."""
        latent = (vectors - self.mean) @ self.modes.T
        rebuilt = self.mean + latent @ self.modes
        return np.max(np.abs(rebuilt - vectors), axis=1) * 100.0

    def sample(
        self, n: int, rng: np.random.Generator | None = None, scale: float = 1.0
    ) -> np.ndarray:
        """Zieht zufaellige Parametersaetze aus der gelernten Verteilung."""
        rng = rng or np.random.default_rng()
        return rng.normal(0.0, self.latent_std * scale, size=(n, self.n_modes))

    def clip_to_bounds(self, latent: np.ndarray) -> np.ndarray:
        """Begrenzt Parameter auf den in der Datenbank beobachteten Bereich."""
        latent = np.asarray(latent, dtype=float)
        return np.clip(latent, self.latent_bounds[:, 0], self.latent_bounds[:, 1])

    def is_valid(self, latent: np.ndarray) -> tuple[bool, str]:
        """Ergibt dieser Parametersatz ein geometrisch brauchbares Profil?"""
        return geometry.is_valid(self.decode_airfoil(latent))

    def sample_valid(
        self,
        n: int,
        rng: np.random.Generator | None = None,
        scale: float = 1.0,
        max_attempts: int = 50,
    ) -> tuple[np.ndarray, float]:
        """Zieht n Parametersaetze, die garantiert gueltige Profile ergeben.

        Liefert zusaetzlich die Trefferquote - also wie gross der Anteil
        brauchbarer Geometrien im Parameterraum ist. Dieser Wert ist fuer die
        spaetere Optimierung wichtig: Ist er sehr niedrig, verschwendet der
        Optimierer viel Rechenzeit auf unbrauchbare Vorschlaege.
        """
        rng = rng or np.random.default_rng()
        accepted: list[np.ndarray] = []
        drawn = 0

        for _ in range(max_attempts):
            batch = self.clip_to_bounds(self.sample(max(n, 32), rng=rng, scale=scale))
            for latent in batch:
                drawn += 1
                if self.is_valid(latent)[0]:
                    accepted.append(latent)
                    if len(accepted) >= n:
                        return np.asarray(accepted), len(accepted) / drawn
        if not accepted:
            raise RuntimeError("Keine gueltigen Profile erzeugbar - Modell pruefen")
        return np.asarray(accepted), len(accepted) / max(drawn, 1)

    # ------------------------------------------------------------------
    # Speichern und Laden
    # ------------------------------------------------------------------

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            x=self.x,
            mean=self.mean,
            modes=self.modes,
            explained_variance_ratio=self.explained_variance_ratio,
            latent_bounds=self.latent_bounds,
            latent_std=self.latent_std,
            n_training_airfoils=self.n_training_airfoils,
            te_bounds=self.te_bounds,
            te_default=self.te_default,
            latent_limits=self.latent_limits,
        )

    @classmethod
    def load(cls, path: str | Path) -> "ProfileDNA":
        data = np.load(path)
        return cls(
            x=data["x"],
            mean=data["mean"],
            modes=data["modes"],
            explained_variance_ratio=data["explained_variance_ratio"],
            latent_bounds=data["latent_bounds"],
            latent_std=data["latent_std"],
            n_training_airfoils=int(data["n_training_airfoils"]),
            te_bounds=data["te_bounds"] if "te_bounds" in data.files else np.array([0.0, 0.03]),
            te_default=float(data["te_default"]) if "te_default" in data.files else 0.0,
            latent_limits=(
                data["latent_limits"] if "latent_limits" in data.files
                else data["latent_bounds"] * 1.5
            ),
        )


def fit(
    dataset: Dataset,
    n_modes: int = 12,
    bounds_percentile: float = 2.0,
    te_max: float | None = None,
) -> ProfileDNA:
    """Lernt die Profil-DNA aus dem Datensatz.

    n_modes           Anzahl der gelernten Grundformen (Formparameter).
    bounds_percentile Wie stark die Wertebereiche an den Raendern beschnitten
                      werden, damit einzelne Ausreisser sie nicht aufblaehen.
    te_max            Obergrenze der Hinterkantendicke (Anteil der Sehne).
                      Bewusst einstellbar: Wie dick die Hinterkante sein darf,
                      ist eine Fertigungsentscheidung (Mindestdicke des
                      Laminats) und keine Eigenschaft der Datenbank.
    """
    vectors = dataset.vectors
    if n_modes > min(vectors.shape):
        raise ValueError(f"n_modes={n_modes} ist groesser als der Datensatz zulaesst")

    mean = vectors.mean(axis=0)
    centered = vectors - mean

    # Singulaerwertzerlegung - numerisch stabiler als die Kovarianzmatrix.
    _, singular_values, right_vectors = np.linalg.svd(centered, full_matrices=False)

    modes = right_vectors[:n_modes]
    variances = singular_values**2 / (len(vectors) - 1)
    explained_ratio = variances[:n_modes] / variances.sum()

    latent = centered @ modes.T
    lower = np.percentile(latent, bounds_percentile, axis=0)
    upper = np.percentile(latent, 100.0 - bounds_percentile, axis=0)
    limits = np.column_stack([latent.min(axis=0), latent.max(axis=0)])

    # Hinterkantendicke: Wertebereich aus der Datenbank, nach unten bis null
    # geoeffnet (scharfe Hinterkante ist immer eine zulaessige Wahl).
    te = np.asarray(dataset.te, dtype=float)
    if te_max is None:
        te_upper = float(np.percentile(te, 100.0 - bounds_percentile)) if len(te) else 0.03
        te_upper = max(te_upper, 0.005)
    else:
        te_upper = float(te_max)
    te_bounds = np.array([0.0, te_upper])
    te_default = float(np.median(te)) if len(te) else 0.0

    return ProfileDNA(
        x=dataset.x,
        mean=mean,
        modes=modes,
        explained_variance_ratio=explained_ratio,
        latent_bounds=np.column_stack([lower, upper]),
        latent_std=latent.std(axis=0),
        n_training_airfoils=len(vectors),
        te_bounds=te_bounds,
        te_default=te_default,
        latent_limits=limits,
    )


def modes_needed_for(dataset: Dataset, target_variance: float = 0.995) -> int:
    """Wie viele Grundformen braucht es fuer einen bestimmten Genauigkeitsgrad?"""
    centered = dataset.vectors - dataset.vectors.mean(axis=0)
    singular_values = np.linalg.svd(centered, compute_uv=False)
    variances = singular_values**2
    cumulative = np.cumsum(variances) / variances.sum()
    return int(np.searchsorted(cumulative, target_variance) + 1)
