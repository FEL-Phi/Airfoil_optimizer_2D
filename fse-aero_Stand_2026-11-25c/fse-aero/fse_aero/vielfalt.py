"""
Genetische Vielfalt eines Laufs aus Phis Framework (seit 21.11.2026).

Wozu
----
Marco hatte bei den kleinen Studien den Eindruck, dass am Ende alle Varianten
von ein, zwei Startentwuerfen abstammen. Dieses Modul macht das messbar, je
Generation:

1. Abstammung: Von welchen Startentwuerfen (Generation 0) stammen die
   Varianten ab?
   - Mit Stammbaum (03_Ergebnisse/stammbaum.csv, schreibt das Team-Framework
     seit 21.11.2026): echte Eltern. Ein Kind erbt je zur Haelfte die
     Abstammung seiner beiden Eltern.
   - Ohne Stammbaum (aeltere Laeufe): Naeherung - jede Variante zaehlt zu dem
     Startentwurf, dem ihre Gene am aehnlichsten sind.
2. Unterschied: wie verschieden die Varianten einer Generation untereinander
   sind (mittlerer Abstand der Gene, in % der Suchspanne).
3. Streuung je Gengruppe: welche Gene noch variieren (Form, Sehne, Winkel,
   Overlap, Gap je Element) und welche schon "eingefroren" sind.

Alle Gene werden dafuer auf ihre Suchgrenzen normiert (0 = Minimum,
1 = Maximum), damit Millimeter, Grad und Formparameter vergleichbar sind.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

STAMMBAUM = "stammbaum.csv"          # 03_Ergebnisse/stammbaum.csv (candidate_id;generation;eltern)
_ID = re.compile(r"OPT_G(?P<g>\d+)_(?P<art>[A-Z]+)_(?P<n>\d+)")
ANTEIL_MIN = 0.05                    # ab 5 % Anteil gilt ein Startentwurf als "noch vertreten"


@dataclass
class Vielfalt:
    ids: list[str]
    generation: np.ndarray                  # je Variante
    namen: list[str]                         # Gene
    x: np.ndarray                            # normiert 0..1, Varianten x Gene
    gerechnet: np.ndarray                    # bool je Variante (status completed)
    eltern: dict[str, list[str]] = field(default_factory=dict)
    echter_stammbaum: bool = False

    @property
    def generationen(self) -> list[int]:
        return sorted({int(g) for g in self.generation})

    @property
    def starts(self) -> list[str]:
        return [i for i, g in zip(self.ids, self.generation) if g == 0]


def kurzname(kennung: str) -> str:
    """OPT_G003_CHILD_0001 -> G03-K01 (wie im AeroTool)."""
    m = _ID.match(kennung)
    return f"G{int(m.group('g')):02d}-K{int(m.group('n')):02d}" if m else kennung


def _zahl(text):
    try:
        return float(str(text).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _grenzen(lauf_ordner: Path) -> dict[str, tuple[float, float]]:
    """Suchgrenzen je Gen aus der Konfiguration des Laufs."""
    for datei in (lauf_ordner / "02_Prozessdateien" / "config_verwendet.json",
                  lauf_ordner.parent / "config.json"):
        try:
            d = json.loads(datei.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        g = {}
        for p in d.get("parameters", []) or []:
            lo, hi = _zahl(p.get("minimum")), _zahl(p.get("maximum"))
            if p.get("name") and lo is not None and hi is not None:
                g[str(p["name"])] = (lo, hi)
        if g:
            return g
    return {}


def lesen(lauf_ordner: Path) -> Vielfalt | None:
    """evaluations.csv (+ stammbaum.csv) eines Laufs lesen. None, wenn es nichts gibt."""
    lauf_ordner = Path(lauf_ordner)
    datei = lauf_ordner / "03_Ergebnisse" / "evaluations.csv"
    try:
        with open(datei, encoding="utf-8-sig", newline="") as f:
            zeilen = list(csv.DictReader(f, delimiter=";"))
    except OSError:
        return None
    if not zeilen:
        return None
    grenzen = _grenzen(lauf_ordner)
    kopf = list(zeilen[0].keys())
    # Gene = alles zwischen "generation" und der ersten Ergebnisspalte, die keine Zahl ist
    try:
        start = kopf.index("generation") + 1
    except ValueError:
        return None
    namen = [n for n in kopf[start:] if n in grenzen] if grenzen else []
    if not namen:                             # ohne Konfiguration: Spalten mit E<k>_ am Anfang
        namen = [n for n in kopf[start:] if re.match(r"E\d+_", n or "")]
    if not namen:
        return None
    ids, gen, roh, ok = [], [], [], []
    gesehen = set()
    for z in zeilen:
        k = str(z.get("candidate_id", "")).strip()
        if not k or k in gesehen:
            continue
        werte = [_zahl(z.get(n)) for n in namen]
        if any(w is None for w in werte):
            continue
        gesehen.add(k)
        ids.append(k)
        gen.append(int(_zahl(z.get("generation")) or 0))
        roh.append(werte)
        ok.append(str(z.get("status", "")).strip().lower() == "completed")
    if not ids:
        return None
    roh = np.asarray(roh, dtype=float)
    lo = np.array([grenzen.get(n, (np.nan, np.nan))[0] for n in namen])
    hi = np.array([grenzen.get(n, (np.nan, np.nan))[1] for n in namen])
    ohne = ~np.isfinite(lo) | ~np.isfinite(hi)
    lo[ohne], hi[ohne] = roh.min(axis=0)[ohne], roh.max(axis=0)[ohne]
    spanne = hi - lo
    bleibt = spanne > 1e-12                    # feste Gene (Spanne 0) tragen nichts bei
    x = (roh[:, bleibt] - lo[bleibt]) / spanne[bleibt]
    v = Vielfalt(ids=ids, generation=np.asarray(gen), namen=[n for n, b in zip(namen, bleibt) if b],
                 x=np.clip(x, 0.0, 1.0), gerechnet=np.asarray(ok))
    try:
        with open(lauf_ordner / "03_Ergebnisse" / STAMMBAUM, encoding="utf-8-sig", newline="") as f:
            for z in csv.DictReader(f, delimiter=";"):
                k = str(z.get("candidate_id", "")).strip()
                e = [t for t in str(z.get("eltern", "")).replace(",", "+").split("+") if t.strip()]
                if k:
                    v.eltern[k] = [t.strip() for t in e]
        v.echter_stammbaum = any(v.eltern.get(k) for k in ids)
    except OSError:
        pass
    return v


def abstammung(v: Vielfalt) -> np.ndarray:
    """Anteile je Startentwurf (Varianten x Starts), Zeilensumme 1."""
    starts = v.starts
    index = {k: i for i, k in enumerate(v.ids)}
    s_index = {k: j for j, k in enumerate(starts)}
    a = np.zeros((len(v.ids), max(1, len(starts))))
    xs = v.x[[index[k] for k in starts]] if starts else None
    # in Reihenfolge der Generationen, damit Eltern vor Kindern stehen
    for i in np.argsort(v.generation, kind="stable"):
        k = v.ids[i]
        if k in s_index:
            a[i, s_index[k]] = 1.0
            continue
        eltern = [index[e] for e in v.eltern.get(k, []) if e in index] if v.echter_stammbaum else []
        if eltern:
            a[i] = np.mean([a[e] for e in eltern], axis=0)
        elif xs is not None:
            a[i, int(np.argmin(np.linalg.norm(xs - v.x[i], axis=1)))] = 1.0
    return a


def unterschied(x: np.ndarray) -> float | None:
    """Mittlerer Abstand aller Paare, als Effektivwert je Gen (0..1 = 0..100 % der Spanne)."""
    n = len(x)
    if n < 2:
        return None
    d = [np.sqrt(np.mean((x[i] - x[j]) ** 2)) for i in range(n) for j in range(i + 1, n)]
    return float(np.mean(d))


def gruppe(name: str) -> str:
    """E2_Flap_1_Mode03_... -> 'E2 Form'; ..._Overlap_mm -> 'E2 Overlap'."""
    m = re.match(r"E(\d+)_", name)
    e = f"E{m.group(1)}" if m else "?"
    n = name.lower()
    if "mode" in n or "hinterkante" in n:
        art = "Form"
    elif "sehne" in n:
        art = "Sehne"
    elif "winkel" in n:
        art = "Winkel"
    elif "overlap" in n:
        art = "Overlap"
    elif "gap" in n:
        art = "Gap"
    else:
        art = "sonst"
    return f"{e} {art}"


def kennzahlen(v: Vielfalt) -> list[dict]:
    """Je Generation: Anzahl, Unterschied, vertretene Startentwuerfe, Streuung je Gruppe."""
    a = abstammung(v)
    gruppen = sorted({gruppe(n) for n in v.namen},
                     key=lambda t: (t.split()[0], ["Form", "Sehne", "Winkel", "Overlap", "Gap",
                                                   "sonst"].index(t.split()[1])))
    spalten = {g: [i for i, n in enumerate(v.namen) if gruppe(n) == g] for g in gruppen}
    aus = []
    for g in v.generationen:
        im = v.generation == g
        anteile = a[im].mean(axis=0) if im.any() else np.zeros(a.shape[1])
        x = v.x[im]
        aus.append({
            "generation": g,
            "anzahl": int(im.sum()),
            "unterschied": unterschied(x),
            "anteile": anteile,
            "vertreten": int((anteile >= ANTEIL_MIN).sum()),
            "groesster": float(anteile.max()) if anteile.size else 0.0,
            "groesster_start": int(np.argmax(anteile)) if anteile.size else 0,
            "streuung": {gr: (float(x[:, s].std(axis=0).mean()) if len(x) > 1 else None)
                         for gr, s in spalten.items()},
        })
    return aus


def zusammenfassung(v: Vielfalt) -> str:
    """Ein, zwei Saetze fuer die Anzeige."""
    k = kennzahlen(v)
    if not k:
        return ""
    erst, letzt = k[0], k[-1]
    starts = v.starts
    art = "laut Stammbaum" if v.echter_stammbaum else "Näherung: ähnlichster Startentwurf"
    t = (f"Generation {letzt['generation']}: Nachkommen von {letzt['vertreten']} der "
         f"{len(starts)} Startentwürfe ({art}); "
         f"{letzt['groesster'] * 100:.0f} % gehen auf {kurzname(starts[letzt['groesster_start']])} zurück.")
    if erst["unterschied"] and letzt["unterschied"] is not None:
        t += (f" Unterschied der Varianten: {erst['unterschied'] * 100:.0f} % → "
              f"{letzt['unterschied'] * 100:.0f} % der Suchspanne.")
    return t


def figur(v: Vielfalt, fig, farben: dict | None = None) -> None:
    """Drei Diagramme in eine matplotlib-Figure: Abstammung, Unterschied, Streuung."""
    f = {"grund": "#ffffff", "text": "#1f2328", "text_2": "#57606a", "linie": "#d0d7de",
         "akzent": "#3b6fb6"}
    f.update(farben or {})
    k = kennzahlen(v)
    starts = v.starts
    gens = [z["generation"] for z in k]
    fig.patch.set_facecolor(f["grund"])
    raster = fig.add_gridspec(2, 2, height_ratios=[1, 1], hspace=0.55, wspace=0.28,
                              left=0.07, right=0.94, top=0.90, bottom=0.10)

    def achse(pos, titel):
        ax = fig.add_subplot(pos)
        ax.set_facecolor(f["grund"])
        ax.set_title(titel, color=f["text"], fontsize=9, loc="left")
        ax.tick_params(colors=f["text_2"], labelsize=7)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(f["linie"])
        return ax

    # 1. Abstammung (gestapelte Balken)
    ax = achse(raster[0, 0], "Von welchen Startentwürfen stammen die Varianten ab?")
    import matplotlib
    karte = matplotlib.colormaps["tab20"]
    unten = np.zeros(len(k))
    viele = len(starts) > 8               # dann nur die bis zum Schluss vertretenen benennen
    for j, s in enumerate(starts):
        werte = np.array([z["anteile"][j] for z in k]) * 100
        name = kurzname(s) if (not viele or werte[-1] > 0) else "_"
        ax.bar(gens, werte, bottom=unten, color=karte(j % 20), width=0.7,
               label=name, edgecolor=f["grund"], linewidth=0.4)
        unten += werte
    ax.set_ylabel("Anteil in %", color=f["text_2"], fontsize=7)
    ax.set_xlabel("Generation", color=f["text_2"], fontsize=7)
    ax.set_xticks(gens)
    ax.set_ylim(0, 100)
    leg = ax.legend(fontsize=5.5, frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0),
                    title="am Ende vertreten" if viele else None, title_fontsize=5.5)
    for t in leg.get_texts():
        t.set_color(f["text_2"])

    # 2. Unterschied
    ax = achse(raster[0, 1], "Wie verschieden sind die Varianten einer Generation?")
    xs = [z["generation"] for z in k if z["unterschied"] is not None]
    ys = [z["unterschied"] * 100 for z in k if z["unterschied"] is not None]
    ax.plot(xs, ys, marker="o", color=f["akzent"], linewidth=1.6)
    for x_, y_ in zip(xs, ys):
        ax.annotate(f"{y_:.0f} %", (x_, y_), textcoords="offset points", xytext=(0, 6),
                    ha="center", fontsize=6.5, color=f["text_2"])
    vertreten = [z["vertreten"] for z in k]
    ax2 = ax.twinx()
    ax2.set_facecolor(f["grund"])
    for s_ in ("left", "bottom", "right"):
        ax2.spines[s_].set_color(f["linie"])
    ax2.bar(gens, vertreten, color=f["akzent"], alpha=0.15, width=0.6)
    ax2.set_ylim(0, max(len(starts), 1) * 1.15)
    ax2.tick_params(colors=f["text_2"], labelsize=7)
    ax2.set_ylabel("vertretene Startentwürfe (Balken)", color=f["text_2"], fontsize=7)
    for s in ("top",):
        ax2.spines[s].set_visible(False)
    ax.set_zorder(ax2.get_zorder() + 1)
    ax.patch.set_visible(False)
    ax.set_ylabel("mittlerer Abstand in % der Suchspanne", color=f["text_2"], fontsize=7)
    ax.set_xlabel("Generation", color=f["text_2"], fontsize=7)
    ax.set_xticks(gens)
    ax.set_ylim(0, max(ys + [10]) * 1.25)

    # 3. Streuung je Gengruppe (Heatmap)
    ax = achse(raster[1, :], "Welche Gene variieren noch? (Streuung je Gruppe, % der Suchspanne)")
    gruppen = list(k[0]["streuung"].keys())
    m = np.array([[np.nan if z["streuung"][g] is None else z["streuung"][g] * 100 for z in k]
                  for g in gruppen])
    bild = ax.imshow(m, aspect="auto", cmap="viridis", vmin=0, vmax=max(30.0, np.nanmax(m) if
                                                                         np.isfinite(m).any() else 30))
    ax.set_yticks(range(len(gruppen)))
    ax.set_yticklabels(gruppen, fontsize=6.5)
    ax.set_xticks(range(len(gens)))
    ax.set_xticklabels([f"G{g}" for g in gens], fontsize=7)
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            if np.isfinite(m[i, j]):
                ax.text(j, i, f"{m[i, j]:.0f}", ha="center", va="center", fontsize=6,
                        color="white" if m[i, j] < 18 else "black")
    cb = fig.colorbar(bild, ax=ax, fraction=0.025, pad=0.01)
    cb.ax.tick_params(labelsize=6, colors=f["text_2"])

    fig.text(0.07, 0.965, zusammenfassung(v), color=f["text"], fontsize=8, ha="left", va="center")
    if not v.echter_stammbaum:
        fig.text(0.07, 0.025, "Ohne Stammbaum (Läufe vor dem 21.11.2026): Abstammung ist eine Näherung "
                 "– jede Variante zählt zum Startentwurf mit den ähnlichsten Genen.",
                 color=f["text_2"], fontsize=6.5, ha="left")
