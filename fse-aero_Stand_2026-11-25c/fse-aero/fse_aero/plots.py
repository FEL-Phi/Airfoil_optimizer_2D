"""
Diagramme zur Beurteilung der Profil-DNA.

Alle Diagramme dienen einer Frage: Ist die Parametrisierung gut genug, um
damit spaeter zu optimieren? Wenn ein Profil sich nicht sauber durch wenige
Parameter darstellen laesst, kann die Optimierung es auch nicht finden.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # kein Bildschirm noetig - laeuft auch auf dem HPC
import matplotlib.pyplot as plt
import numpy as np

from .dataset import Dataset
from .parametrization import ProfileDNA

# Geprueft auf Farbfehlsichtigkeit (Protanopie/Deuteranopie/Tritanopie).
BLUE, ORANGE, GREEN, PURPLE = "#2563eb", "#ea580c", "#059669", "#7c3aed"
SURFACE = "#fcfcfb"
INK = "#1f2328"
INK_MUTED = "#6b7280"
GRID = "#e3e3e0"

_STYLE = {
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": GRID,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "text.color": INK,
    "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED,
    "grid.color": GRID,
    "font.size": 10,
    "axes.grid": True,
    "grid.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.dpi": 130,
}


def _finish(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)
    return path


def plot_variance(dna: ProfileDNA, path: str | Path) -> Path:
    """Wie viel Profilform steckt in wie vielen Parametern?"""
    with plt.rc_context(_STYLE):
        fig, ax = plt.subplots(figsize=(7.2, 4.2))
        modes = np.arange(1, dna.n_modes + 1)
        cumulative = dna.cumulative_variance * 100.0

        ax.plot(modes, cumulative, color=BLUE, linewidth=2.0, marker="o", markersize=5)

        for threshold, label in ((99.0, "99 %"), (99.9, "99,9 %")):
            if cumulative[-1] >= threshold:
                needed = int(np.searchsorted(cumulative, threshold) + 1)
                ax.axvline(needed, color=INK_MUTED, linewidth=1.0, linestyle=":")
                # Beschriftung nach links kippen, wenn sie sonst aus dem Bild laeuft.
                to_the_right = needed < 0.65 * dna.n_modes
                ax.annotate(
                    f"{label} mit {needed} Parametern",
                    xy=(needed, threshold),
                    xytext=(needed + (0.35 if to_the_right else -0.35), threshold - 3.5),
                    ha="left" if to_the_right else "right",
                    color=INK_MUTED,
                    fontsize=9,
                )

        ax.set_xlabel("Anzahl Parameter (Grundformen)")
        ax.set_ylabel("erfasste Formvielfalt [%]")
        ax.set_title(
            f"Wie viele Parameter beschreiben ein Profil?\n"
            f"{dna.n_training_airfoils} Profile der UIUC-Datenbank",
            fontsize=11,
            loc="left",
        )
        ax.set_xticks(modes)
        ax.set_ylim(min(90.0, cumulative[0] - 2), 100.4)
    return _finish(fig, Path(path))


def plot_modes(dna: ProfileDNA, path: str | Path, n_show: int = 6) -> Path:
    """Was bewirkt jeder einzelne Parameter geometrisch?"""
    n_show = min(n_show, dna.n_modes)
    cols = 3
    rows = int(np.ceil(n_show / cols))

    with plt.rc_context(_STYLE):
        fig, axes = plt.subplots(rows, cols, figsize=(4.0 * cols, 2.1 * rows))
        axes = np.atleast_1d(axes).ravel()

        for i in range(n_show):
            ax = axes[i]
            amplitude = 2.0 * dna.latent_std[i]
            for sign, color, label in ((+1, ORANGE, "Parameter +"), (-1, BLUE, "Parameter −")):
                latent = np.zeros(dna.n_modes)
                latent[i] = sign * amplitude
                foil = dna.decode_airfoil(latent)
                ax.plot(foil.x, foil.y_upper, color=color, linewidth=1.6, label=label)
                ax.plot(foil.x, foil.y_lower, color=color, linewidth=1.6)

            mean_foil = dna.decode_airfoil(np.zeros(dna.n_modes))
            ax.plot(mean_foil.x, mean_foil.y_upper, color=INK_MUTED, linewidth=1.0, linestyle="--")
            ax.plot(mean_foil.x, mean_foil.y_lower, color=INK_MUTED, linewidth=1.0, linestyle="--")

            ax.set_title(
                f"Parameter {i + 1} — {dna.explained_variance_ratio[i] * 100:.1f} % der Formvielfalt",
                fontsize=9.5,
                loc="left",
            )
            ax.set_aspect("equal")
            ax.set_ylim(-0.22, 0.22)
            ax.grid(alpha=0.5)
            if i == 0:
                ax.legend(fontsize=8, frameon=False, loc="lower right")

        for ax in axes[n_show:]:
            ax.axis("off")

        fig.suptitle(
            "Die gelernten Grundformen (gestrichelt: Mittelwertprofil)",
            fontsize=11,
            x=0.02,
            ha="left",
        )
        fig.tight_layout(rect=(0, 0, 1, 0.96))
    return _finish(fig, Path(path))


def plot_reconstructions(
    dna: ProfileDNA, dataset: Dataset, names: list[str], path: str | Path
) -> Path:
    """Vergleich Original gegen die aus wenigen Parametern zurueckgerechnete Form."""
    found = []
    for name in names:
        try:
            found.append((name, dataset.index_of(name)))
        except KeyError:
            continue
    if not found:
        found = [(dataset.names[i], i) for i in range(min(4, len(dataset)))]

    rows = len(found)
    with plt.rc_context(_STYLE):
        fig, axes = plt.subplots(rows, 1, figsize=(7.6, 1.9 * rows))
        axes = np.atleast_1d(axes)

        for ax, (label, index) in zip(axes, found):
            original = dataset.airfoil(index)
            params = dna.parameters_of(dataset.vectors[index], dataset.te[index])
            rebuilt = dna.profile(params)
            error = np.max(np.abs(rebuilt.vector - original.vector)) * 100.0

            ax.plot(original.x, original.y_upper, color=INK, linewidth=2.0, label="Original")
            ax.plot(original.x, original.y_lower, color=INK, linewidth=2.0)
            ax.plot(
                rebuilt.x,
                rebuilt.y_upper,
                color=ORANGE,
                linewidth=1.6,
                linestyle="--",
                label=f"aus {dna.n_modes} Parametern",
            )
            ax.plot(rebuilt.x, rebuilt.y_lower, color=ORANGE, linewidth=1.6, linestyle="--")

            ax.set_title(
                f"{label}  —  groesste Abweichung {error:.3f} % der Sehnenlaenge",
                fontsize=9.5,
                loc="left",
            )
            ax.set_aspect("equal")
            ax.grid(alpha=0.5)

        axes[0].legend(fontsize=8.5, frameon=False, loc="lower right")
        fig.tight_layout()
    return _finish(fig, Path(path))


def plot_error_distribution(dna: ProfileDNA, dataset: Dataset, path: str | Path) -> Path:
    """Wie gut wird die gesamte Datenbank getroffen?"""
    errors = dna.reconstruction_errors(dataset.vectors)

    with plt.rc_context(_STYLE):
        fig, ax = plt.subplots(figsize=(7.2, 4.0))
        ax.hist(errors, bins=60, color=BLUE, edgecolor=SURFACE, linewidth=0.5)

        median = float(np.median(errors))
        p95 = float(np.percentile(errors, 95))
        for value, color, label in ((median, ORANGE, "Median"), (p95, PURPLE, "95 % der Profile")):
            ax.axvline(value, color=color, linewidth=2.0)
            ax.annotate(
                f"{label}: {value:.3f} %",
                xy=(value, ax.get_ylim()[1] * 0.8),
                xytext=(6, 0),
                textcoords="offset points",
                color=color,
                fontsize=9,
            )

        ax.set_xlabel("groesste Abweichung vom Original [% der Sehnenlaenge]")
        ax.set_ylabel("Anzahl Profile")
        ax.set_title(
            f"Genauigkeit ueber die gesamte Datenbank ({len(errors)} Profile, "
            f"{dna.n_modes} Parameter)",
            fontsize=11,
            loc="left",
        )
        ax.set_xlim(0, float(np.percentile(errors, 99.5)))
    return _finish(fig, Path(path))


def plot_curvature(
    dna: ProfileDNA, dataset: Dataset, reference: str, path: str | Path, seed: int = 0
) -> Path:
    """Krümmungsverlauf - das strengere Glattheitskriterium.

    Eine Kontur kann glatt aussehen und trotzdem eine welllige Kruemmung haben.
    Da der Druckverlauf eng mit der Kruemmung zusammenhaengt, erzeugen solche
    Wellen Stoerungen im Druckverlauf und koennen einen fruehen Umschlag oder
    Abloesung ausloesen. Dieses Diagramm macht das sichtbar.
    """
    from .geometry import curvature, waviness

    try:
        index = dataset.index_of(reference)
    except KeyError:
        index = 0
    original = dataset.airfoil(index)
    rebuilt = dna.profile(dna.parameters_of(dataset.vectors[index], dataset.te[index]))
    generated = dna.profile(dna.sample_valid(1, rng=np.random.default_rng(seed))[0][0])

    series = [
        (original, INK, f"Original ({dataset.names[index][:24]})"),
        (rebuilt, ORANGE, f"aus {dna.n_modes} Parametern"),
        (generated, GREEN, "neu erzeugtes Profil"),
    ]

    with plt.rc_context(_STYLE):
        fig, (ax_top, ax) = plt.subplots(
            2, 1, figsize=(7.6, 6.0), gridspec_kw={"height_ratios": [1, 2.1]}
        )

        for foil, color, label in series:
            ax_top.plot(foil.x, foil.y_upper, color=color, linewidth=1.8, label=label)
            ax_top.plot(foil.x, foil.y_lower, color=color, linewidth=1.8)
        ax_top.set_aspect("equal")
        ax_top.set_ylim(-0.16, 0.20)
        ax_top.legend(fontsize=8.5, frameon=False, loc="upper right", ncol=1)
        ax_top.set_title("Kontur - hier sieht alles glatt aus", fontsize=10, loc="left")
        ax_top.grid(alpha=0.5)

        for foil, color, label in series:
            k = curvature(foil.x, foil.y_upper)
            # Nase und Hinterkante ausblenden: dort liegen die Punkte so dicht,
            # dass die numerische Ableitung Zahlenfehler stark verstaerkt.
            mask = (foil.x > 0.02) & (foil.x < 0.98)
            ax.plot(
                foil.x[mask],
                k[mask],
                color=color,
                linewidth=1.8,
                label=f"{label} — {waviness(foil.x, foil.y_upper)} Wechsel",
            )

        ax.axhline(0.0, color=INK_MUTED, linewidth=1.0, linestyle=":")
        ax.set_xlabel("x / Sehnenlaenge")
        ax.set_ylabel("Kruemmung der Oberseite")
        ax.set_title(
            "Kruemmung - hier zeigen sich Unterschiede\n"
            "(Vorzeichenwechsel = Welligkeit; glatte Profile haben sehr wenige)",
            fontsize=10,
            loc="left",
        )
        ax.legend(fontsize=8.5, frameon=False)
        ax.set_ylim(-2.5, 0.6)
        fig.tight_layout()
    return _finish(fig, Path(path))


def plot_generated(dna: ProfileDNA, path: str | Path, n: int = 9, seed: int = 0) -> Path:
    """Neue, nie dagewesene Profile aus zufaelligen Parametern."""
    rng = np.random.default_rng(seed)
    samples, _ = dna.sample_valid(n, rng=rng)

    cols = 3
    rows = int(np.ceil(n / cols))
    with plt.rc_context(_STYLE):
        fig, axes = plt.subplots(rows, cols, figsize=(3.6 * cols, 1.7 * rows))
        axes = np.atleast_1d(axes).ravel()

        for i in range(n):
            foil = dna.profile(samples[i])
            ax = axes[i]
            ax.plot(foil.x, foil.y_upper, color=GREEN, linewidth=1.8)
            ax.plot(foil.x, foil.y_lower, color=GREEN, linewidth=1.8)
            ax.fill_between(foil.x, foil.y_lower, foil.y_upper, color=GREEN, alpha=0.12)
            ax.set_aspect("equal")
            ax.set_ylim(-0.2, 0.2)
            ax.set_title(
                f"Dicke {foil.max_thickness * 100:.1f} %, "
                f"Woelbung {foil.max_camber * 100:+.1f} %",
                fontsize=8.5,
                loc="left",
            )
            ax.grid(alpha=0.4)

        for ax in axes[n:]:
            ax.axis("off")

        fig.suptitle(
            "Neu erzeugte Profile - jedes entstand aus nur "
            f"{dna.n_modes} Zahlen",
            fontsize=11,
            x=0.02,
            ha="left",
        )
        fig.tight_layout(rect=(0, 0, 1, 0.95))
    return _finish(fig, Path(path))


def plot_pressure(placed, result, path: str | Path) -> Path:
    """Anordnung und zugehoerige Druckverteilung uebereinander.

    Oben der Fluegel im Massstab, unten der Druckbeiwert ueber derselben
    x-Achse. So liegt jede Saugspitze genau unter der Stelle, an der sie
    entsteht - das ist beim Mehrelementfluegel die halbe Miete, weil man
    sofort sieht, welches Element die Arbeit macht.
    """
    farben = [BLUE, ORANGE, GREEN, PURPLE, "#be123c", "#0891b2", "#4d7c0f", "#9333ea"]

    with plt.rc_context(_STYLE):
        fig, (ax, ax_cp) = plt.subplots(
            2, 1, figsize=(9.0, 7.4), sharex=True,
            gridspec_kw={"height_ratios": [1.25, 1.0], "hspace": 0.08})

        alle_punkte = np.vstack([item.contour for item in placed])
        for item in placed:
            farbe = farben[item.index % len(farben)]
            ax.plot(item.contour[:, 0], item.contour[:, 1], color=farbe, lw=1.8)
        ax.set_aspect("equal")
        # Der Boden liegt weit unter dem Fluegel. Ihn mitzuzeichnen machte das
        # Bild fast leer, deshalb steht der Abstand als Text daneben.
        rand = 0.12 * np.ptp(alle_punkte[:, 1])
        ax.set_ylim(alle_punkte[:, 1].min() - 2.2 * rand, alle_punkte[:, 1].max() + rand)
        ax.annotate(
            f"Boden (y = 0) liegt {alle_punkte[:, 1].min():.0f} mm tiefer",
            xy=(0.01, 0.03), xycoords="axes fraction", fontsize=8, color=INK_MUTED)
        ax.set_ylabel("Hoehe ueber Boden [mm]")
        ax.set_title(
            f"Abtriebsbeiwert cz = {result.c_abtrieb:.3f} "
            f"({'mit' if result.bodeneffekt else 'ohne'} Bodeneffekt, "
            f"bezogen auf {result.c_ref_mm:.0f} mm Gesamttiefe)",
            loc="left")

        for body in result.bodies:
            farbe = farben[body.index % len(farben)]
            x = np.append(body.points[:, 0], body.points[0, 0])
            cp = np.append(body.cp, body.cp[0])
            ax_cp.plot(x, cp, color=farbe, lw=1.4,
                       label=f"{body.name}: cz = {body.c_abtrieb:+.3f}")
        ax_cp.axhline(0.0, color=INK_MUTED, lw=0.8, ls=":")

        alle = np.concatenate([b.cp for b in result.bodies])
        low = float(np.clip(min(-1.5, np.percentile(alle, 2.0) * 1.2), -12.0, -1.5))
        ax_cp.set_ylim(1.15, low)
        ax_cp.set_ylabel("Druckbeiwert cp")
        ax_cp.set_xlabel("x [mm]  (nach hinten, 0 = Nase des ersten Elements)")
        ax_cp.legend(loc="upper right", fontsize=8, framealpha=0.9)
        if result.cp_min < low:
            ax_cp.set_title(
                f"Achse begrenzt - tiefster Wert ist cp = {result.cp_min:.1f} "
                "an der Nase", loc="left", fontsize=8, color=INK_MUTED)

    return _finish(fig, Path(path))


def plot_optimierung(ergebnis, path: str | Path) -> Path:
    """Verlauf des Optimierungslaufs ueber die Generationen.

    Drei Dinge stehen darin, und alle drei gehoeren in eine Facharbeit:
    ob der Lauf konvergiert ist, wie weit die Population dem Besten folgt,
    und wie schnell sie ueberhaupt in den zulaessigen Bereich gefunden hat.
    Ohne das Letzte ist nicht zu beurteilen, ob die Grenzen sinnvoll gesetzt
    waren - fand kaum ein Kandidat hinein, war die Suche vor allem mit dem
    Regelwerk beschaeftigt und nicht mit Aerodynamik.
    """
    verlauf = ergebnis.verlauf
    generationen = np.arange(1, len(verlauf.beste) + 1)

    with plt.rc_context(_STYLE):
        fig, (ax, ax_n) = plt.subplots(
            2, 1, figsize=(8.6, 6.0), sharex=True,
            gridspec_kw={"height_ratios": [1.7, 1.0], "hspace": 0.12})

        ax.plot(generationen, verlauf.beste, color=BLUE, lw=2.0, label="Bester")
        ax.plot(generationen, verlauf.mittel, color=ORANGE, lw=1.3, ls="--",
                label="Mittel der Zulaessigen")
        ax.set_ylabel("Guete  (mittlerer Abtrieb minus Schwankung)")
        ax.legend(loc="lower right", fontsize=9)
        bester = ergebnis.bester
        ax.set_title(
            f"{ergebnis.generationen} Generationen, {ergebnis.einstellungen.population} "
            f"je Generation, {ergebnis.bewertungen} Bewertungen in "
            f"{ergebnis.dauer_s / 60:.1f} min\n"
            f"Bester: cz = {bester.cz_nenn:.3f}, Schwankung {bester.cz_schwankung:.3f}, "
            f"Druckrueckgewinn {bester.rueckgewinn:.3f}", loc="left", fontsize=10)

        anteil = np.array(verlauf.zulaessige) / ergebnis.einstellungen.population * 100
        ax_n.fill_between(generationen, anteil, color=GREEN, alpha=0.25)
        ax_n.plot(generationen, anteil, color=GREEN, lw=1.5)
        ax_n.set_ylim(0, 100)
        ax_n.set_ylabel("zulaessige\nKandidaten [%]")
        ax_n.set_xlabel("Generation")

    return _finish(fig, Path(path))


def plot_auswahl(kandidaten, konturen, path: str | Path) -> Path:
    """Die Auswahlliste nebeneinander - was faehrt man in die Simulation?

    kandidaten: Liste von Bewertungen, konturen: je Kandidat die Liste der
    platzierten Elemente.
    """
    farben = [BLUE, ORANGE, GREEN, PURPLE, "#be123c"]
    anzahl = len(kandidaten)

    with plt.rc_context(_STYLE):
        fig, achsen = plt.subplots(anzahl, 1, figsize=(8.8, 2.0 * anzahl + 0.6),
                                   sharex=True, gridspec_kw={"hspace": 0.32})
        if anzahl == 1:
            achsen = [achsen]

        for n, (ax, kandidat, platziert) in enumerate(zip(achsen, kandidaten, konturen)):
            farbe = farben[n % len(farben)]
            for item in platziert:
                ax.plot(item.contour[:, 0], item.contour[:, 1], color=farbe, lw=1.6)
            ax.set_aspect("equal")
            ax.set_ylabel("y [mm]")
            spalte = "  ".join(f"{g:.1f}" for g in kandidat.spalte_mm)
            ax.set_title(
                f"Kandidat {n + 1}:  cz = {kandidat.cz_nenn:.3f}   "
                f"Schwankung {kandidat.cz_schwankung:.3f}   "
                f"cp_min {kandidat.cp_min:.2f}   "
                f"Rueckgewinn {kandidat.rueckgewinn:.3f}   "
                f"Spalte {spalte} mm", loc="left", fontsize=9)
        achsen[-1].set_xlabel("x [mm]  (nach hinten, 0 = Nase des ersten Elements)")

    return _finish(fig, Path(path))


def plot_grenzlinie(ergebnis, path: str | Path) -> Path:
    """Abtrieb gegen Ablosegefahr - die Grenzlinie der besten Kompromisse.

    Jeder Punkt ist ein durchgerechneter Entwurf. Nach rechts steigt der
    Abtrieb, nach oben die Ablosegefahr. Die Frage "welcher ist der beste?"
    hat hier keine einzige Antwort: Mehr Abtrieb kostet fast immer mehr
    Risiko. Auf der Linie liegen die Entwuerfe, bei denen das eine ohne das
    andere nicht mehr zu haben ist - und genau die gehoeren in die Simulation.
    """
    front = ergebnis.front
    auswahl = ergebnis.auswahl
    if not front:
        front = auswahl

    with plt.rc_context(_STYLE):
        fig, ax = plt.subplots(figsize=(7.8, 5.0))

        cz = [b.cz_mittel for b in front]
        rg = [b.rueckgewinn for b in front]
        ax.plot(cz, rg, color=BLUE, lw=1.4, marker="o", markersize=4,
                label="Grenzlinie der besten Kompromisse")

        grenze = ergebnis.erbgut.grenzen.max_rueckgewinn
        ax.axhline(grenze, color=ORANGE, lw=1.6, ls="--")
        ax.annotate(f"Ablosegrenze {grenze:.2f}", xy=(0.01, grenze),
                    xycoords=("axes fraction", "data"), xytext=(0, 4),
                    textcoords="offset points", color=ORANGE, fontsize=9)

        for n, kandidat in enumerate(auswahl, start=1):
            ax.plot(kandidat.cz_mittel, kandidat.rueckgewinn, marker="s",
                    markersize=9, color=PURPLE, zorder=5,
                    markerfacecolor="none", markeredgewidth=1.8)
            ax.annotate(f"{n}", xy=(kandidat.cz_mittel, kandidat.rueckgewinn),
                        xytext=(7, -3), textcoords="offset points",
                        color=PURPLE, fontsize=9, fontweight="bold")

        ax.set_xlabel("Abtriebsbeiwert cz  (Mittel ueber die Fahrhoehen)")
        ax.set_ylabel("Druckrueckgewinn  (je hoeher, desto naeher am Abreissen)")
        ax.set_title("Was mehr Abtrieb an Sicherheitsabstand kostet\n"
                     "Quadrate: die Kandidaten fuer die Simulation",
                     loc="left", fontsize=10)
        ax.legend(loc="lower right", fontsize=9)

    return _finish(fig, Path(path))


def plot_schleifenverlauf(zustand: dict, path: str | Path) -> Path:
    """Wie der Schleifenlauf vorangekommen ist - eine Seite, zwei Fragen.

    Oben: Hat sich noch etwas getan? Die duenne Linie ist der Beste der
    jeweiligen Generation, die dicke der Beste ueberhaupt. Laeuft die dicke
    Linie waagerecht aus, war der Rest Rechenzeit ohne Ertrag - genau
    darauf reagiert der Stillstandsabbruch.

    Unten: Worauf beruhen die Zahlen? Eine Generation, in der die Haelfte
    der Kandidaten durchgefallen ist, hat einen schmaleren Boden als eine,
    in der alle gerechnet wurden. Steigt der graue Anteil an, stimmt
    meistens etwas mit der Geometrie oder der Simulation nicht, nicht mit
    der Aerodynamik.
    """
    verlauf = list(zustand.get("verlauf") or [])
    cfg = zustand.get("konfiguration", {})
    if not verlauf:
        raise ValueError("Der Lauf hat noch keine abgeschlossene Generation.")

    gen = np.array([v["generation"] for v in verlauf], dtype=float)
    beste = np.array([v["bester"] for v in verlauf], dtype=float)
    mittel = np.array([v["mittel"] for v in verlauf], dtype=float)
    bewertet = np.array([v["bewertet"] for v in verlauf], dtype=float)
    gescheitert = np.array([v["gescheitert"] for v in verlauf], dtype=float)
    fuehrend = np.maximum.accumulate(beste)

    zielgroesse = str(cfg.get("zielgroesse", "Guete"))
    richtung = str(cfg.get("richtung", "maximieren"))
    achse = f"Guete  ({zielgroesse}, {richtung})"

    with plt.rc_context(_STYLE):
        fig, (ax, ax_n) = plt.subplots(
            2, 1, figsize=(8.6, 6.0), sharex=True,
            gridspec_kw={"height_ratios": [1.8, 1.0], "hspace": 0.12})

        ax.plot(gen, fuehrend, color=BLUE, lw=2.4, label="Bester ueberhaupt")
        ax.plot(gen, beste, color=BLUE, lw=1.0, alpha=0.45,
                label="Bester der Generation")
        ax.plot(gen, mittel, color=ORANGE, lw=1.3, ls="--",
                label="Mittel der Bewerteten")
        ax.set_ylabel(achse)
        ax.legend(loc="lower right", fontsize=9)

        grund = zustand.get("abbruchgrund")
        kopf = (f"{len(verlauf)} Generationen gerechnet, "
                f"{int(bewertet.sum())} Bewertungen, "
                f"{int(gescheitert.sum())} Ausfaelle")
        if grund:
            kopf += "\nEnde: " + textwrap.fill(str(grund), 74,
                                               subsequent_indent="      ")
        ax.set_title(kopf, loc="left", fontsize=10)

        ax_n.bar(gen, bewertet, color=GREEN, alpha=0.55, width=0.8,
                 label="bewertet")
        ax_n.bar(gen, gescheitert, bottom=bewertet, color=INK_MUTED,
                 alpha=0.45, width=0.8, label="gescheitert")
        ax_n.set_ylabel("Kandidaten")
        ax_n.set_xlabel("Generation")
        # Luft ueber den Balken, damit die Beschriftung sie nicht verdeckt.
        ax_n.set_ylim(0, float(np.max(bewertet + gescheitert)) * 1.35 + 1.0)
        ax_n.legend(loc="upper right", fontsize=8, ncol=2)

    return _finish(fig, Path(path))


def plot_schleifenbeste(eintraege: list[dict], konturen: list, path: str | Path) -> Path:
    """Die Bestenliste eines Schleifenlaufs untereinander.

    eintraege: die gespeicherten Eintraege (Generation, Nummer, Guete,
    Werte), konturen: je Eintrag die Liste der platzierten Elemente.

    Absichtlich untereinander und nicht uebereinander: Es geht nicht darum,
    Unterschiede von zwei Millimetern zu sehen, sondern darum, zu erkennen,
    ob die Suche fuenf Varianten desselben Entwurfs gefunden hat oder fuenf
    verschiedene Ideen. Das sieht man nebeneinander besser als im Stapel.
    """
    farben = [BLUE, ORANGE, GREEN, PURPLE, "#be123c"]
    anzahl = len(eintraege)
    if anzahl == 0:
        raise ValueError("Die Bestenliste ist leer.")

    with plt.rc_context(_STYLE):
        fig, achsen = plt.subplots(anzahl, 1, figsize=(8.8, 2.0 * anzahl + 0.6),
                                   sharex=True, gridspec_kw={"hspace": 0.34})
        if anzahl == 1:
            achsen = [achsen]

        for n, (ax, eintrag, platziert) in enumerate(zip(achsen, eintraege, konturen)):
            farbe = farben[n % len(farben)]
            for item in platziert:
                ax.plot(item.contour[:, 0], item.contour[:, 1], color=farbe, lw=1.6)
            ax.set_aspect("equal")
            ax.set_ylabel("y [mm]")
            from .schleife import kernwerte_text
            zusatz = kernwerte_text(eintrag.get("werte") or {})
            xs = [x for item in platziert for x in (item.contour[:, 0].min(),
                                                    item.contour[:, 0].max())]
            if xs:
                zusatz += (("   " if zusatz else "")
                           + f"Laenge {max(xs) - min(xs):.0f} mm")
            ax.set_title(
                f"Platz {n + 1}:  Guete {eintrag['guete']:.4f}   "
                f"(Generation {eintrag['generation']}, "
                f"Kandidat {eintrag['nummer']})"
                + (f"\n{zusatz}" if zusatz else ""), loc="left", fontsize=9)
        achsen[-1].set_xlabel(
            "x [mm]  (nach hinten, 0 = Nase des Hauptelements)")

    return _finish(fig, Path(path))
