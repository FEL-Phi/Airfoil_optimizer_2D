"""
Statistische Auswertung von Laeufen (seit 22.11.2026).

Fuer einen oder mehrere Laeufe entstehen Bilder und ein Bericht
(statistik.md + kennzahlen.json). Grundlage ist dieselbe Zeile je Variante
wie in der zentralen Ergebnistabelle (fse_aero/sammeltabelle.py).

Was ausgewertet wird
--------------------
1. Optimierungsverlauf: c_L und c_D je Generation als Boxplot (wie Phis
   Konvergenzbild), bester Wert bisher, Anteil zulaessiger Varianten.
2. Pareto: c_L ueber c_D, Farbe = Generation, die nicht uebertroffenen
   Varianten (Pareto-Front) hervorgehoben. Seit 24.11.2026 (Entscheidung
   Marco) mit der Faustregel dC_D/dC_L <= 3 (de Wilde 2021): Entlang der
   Front lohnt mehr Abtrieb, solange der zusaetzliche Widerstand hoechstens
   dreimal so gross ist. Die Stelle, ab der ein Schritt teurer wird, ist
   markiert. Die Regel gilt fuers ganze Auto (Rundenzeit); fuer den
   Frontfluegel allein ist sie eine Orientierung (Abtriebsverteilung,
   Wirkung auf Seiten- und Heckfluegel zaehlen nicht mit).
3. Einfluss der Gene: Rangkorrelation nach Spearman zwischen jedem Gen und
   c_L bzw. c_D (nur gerechnete Varianten), mit p-Wert. Spearman statt
   Pearson, weil es nur einen gleichsinnigen, nicht unbedingt linearen
   Zusammenhang voraussetzt und gegen Ausreisser robust ist. Bei wenigen
   Varianten sind die Werte nur Hinweise (der Bericht nennt n).
4. Konvergenz der Rechnungen: Residuen am Ende, Anteil "konvergiert",
   Schwankung von c_L im Mittelungsfenster je Winkel, Anteil ruhiger
   (stationaerer) Rechnungen je Winkel, Abbruchgrund, Rechenzeit. Wenn die
   Verlaufsdateien da sind (Daten/verlauf_cl_AOA_k.csv): alle c_L-Verlaeufe
   uebereinander.
5. Abloesung: c_L ueber dem Anstellwinkel je Variante, Rueckstroemung je
   Winkel, Abloesewinkel.
6. Vielfalt (fse_aero/vielfalt.py).
7. Fehler: Anteil und Gruende.
8. Vergleich mehrerer Laeufe in einer Tabelle und einem Bild.
"""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from . import sammeltabelle

GRUPPEN_FARBEN = ["#3b6fb6", "#c0504d", "#2e8b57", "#8064a2", "#d08a1d", "#4bacc6", "#7f7f7f"]


# ----------------------------------------------------------------------
# Daten
# ----------------------------------------------------------------------

@dataclass
class Laufdaten:
    name: str
    ordner: Path
    zeilen: list[dict]
    lauf: dict

    @property
    def ok(self) -> list[dict]:
        return [z for z in self.zeilen if z["status"] == "ok" and _f(z.get("cl_nutzbar")) is not None]

    @property
    def generationen(self) -> list[int]:
        return sorted({int(z["generation"]) for z in self.zeilen})

    @property
    def winkel(self) -> list[float]:
        w = {float(k.split("@")[1]) for z in self.zeilen for k in z if k.startswith("cl@")}
        return sorted(w)

    @property
    def gene(self) -> list[str]:
        return [k for k in (self.zeilen[0] if self.zeilen else {}) if re.match(r"E\d+_", k)]


def _f(w):
    try:
        x = float(w)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def _wt(w: float) -> str:
    return f"{w:+g}".replace("+0", "0")


def laden(ordner: Path, name: str = "") -> Laufdaten:
    zeilen, lauf = sammeltabelle.zeilen_eines_laufs(Path(ordner))
    return Laufdaten(name=name or lauf["lauf"], ordner=Path(ordner), zeilen=zeilen, lauf=lauf)


def kurzer_gen_name(g: str) -> str:
    """E2_Flap_1_Winkel_zum_Vorgaenger_grad -> E2 Winkel zum Vorgaenger."""
    m = re.match(r"E(\d+)_(?:Hauptelement|Flap_\d+|Slat|Element_\d+)_(.*)", g)
    rest = m.group(2) if m else g
    rest = re.sub(r"_(mm|grad|prozent)$", "", rest)
    rest = re.sub(r"Mode(\d+)_", r"Form \1 ", rest)
    return (f"E{m.group(1)} " if m else "") + rest.replace("_", " ")


# ----------------------------------------------------------------------
# Kennzahlen
# ----------------------------------------------------------------------

def pareto_maske(cl: np.ndarray, cd: np.ndarray) -> np.ndarray:
    """True fuer Varianten, die keine andere zugleich in c_L (groesser) und c_D (kleiner) schlaegt."""
    n = len(cl)
    m = np.ones(n, bool)
    for i in range(n):
        besser = (cl >= cl[i]) & (cd <= cd[i]) & ((cl > cl[i]) | (cd < cd[i]))
        if besser.any():
            m[i] = False
    return m


# Faustregel (de Wilde 2021, Langfassung Lit. [53]): mehr Abtrieb lohnt, solange
# dC_D / dC_L <= 3 bleibt. Beide Beiwerte mit derselben Bezugsflaeche, daher
# gilt das Verhaeltnis unabhaengig von ihr.
FAUSTREGEL_DCD_DCL = 3.0


def faustregel(cl: np.ndarray, cd: np.ndarray, maske: np.ndarray,
               grenze: float = FAUSTREGEL_DCD_DCL) -> dict:
    """Faustregel entlang der Pareto-Front (nach c_L aufsteigend).

    Rueckgabe: {"punkte": Indizes der Front (aufsteigend), "steigungen":
    dC_D/dC_L je Schritt, "grenze_index": letzter Punkt, bis zu dem jeder
    Schritt die Regel einhaelt (None bei weniger als 2 Punkten),
    "ueberschritten": ob danach ein Schritt teurer ist}."""
    idx = np.where(np.asarray(maske, bool))[0]
    idx = idx[np.argsort(np.asarray(cl, float)[idx], kind="stable")]
    steig = []
    for a, b in zip(idx[:-1], idx[1:]):
        dcl = float(cl[b] - cl[a])
        steig.append(float(cd[b] - cd[a]) / dcl if dcl > 1e-12 else math.inf)
    if len(idx) < 2:
        return {"punkte": [int(i) for i in idx], "steigungen": [], "grenze_index": None,
                "ueberschritten": False, "grenze": grenze}
    k = next((j for j, s in enumerate(steig) if s > grenze), None)
    return {"punkte": [int(i) for i in idx], "steigungen": steig,
            "grenze_index": int(idx[k] if k is not None else idx[-1]),
            "ueberschritten": k is not None, "grenze": grenze}


def einfluss(d: Laufdaten, ziel: str) -> list[dict]:
    """Spearman-Rangkorrelation jedes Gens mit cl_nutzbar bzw. cd."""
    from scipy.stats import spearmanr
    ok = d.ok
    y = np.array([_f(z.get(ziel)) for z in ok], float)
    aus = []
    for g in d.gene:
        x = np.array([_f(z.get(g)) for z in ok], float)
        gut = np.isfinite(x) & np.isfinite(y)
        if gut.sum() < 5 or np.ptp(x[gut]) < 1e-12 or np.ptp(y[gut]) < 1e-12:
            continue
        r, p = spearmanr(x[gut], y[gut])
        if np.isfinite(r):
            aus.append({"gen": g, "rho": float(r), "p": float(p), "n": int(gut.sum())})
    # Viele Gene werden gleichzeitig getestet: bei 70 Genen sind bei p < 0,05 schon
    # ~3 Treffer reiner Zufall. Darum zusaetzlich q nach Benjamini-Hochberg
    # (Anteil falscher Treffer unter den "signifikanten" hoechstens 5 %).
    m = len(aus)
    for rang, e in enumerate(sorted(aus, key=lambda e: e["p"]), start=1):
        e["q"] = min(1.0, e["p"] * m / rang)
    q_min = 1.0
    for e in sorted(aus, key=lambda e: -e["p"]):
        q_min = min(q_min, e["q"])
        e["q"] = q_min
    return sorted(aus, key=lambda e: -abs(e["rho"]))


def fehler_art(text: str) -> str:
    t = (text or "").lower()
    if "vertex-connected" in t:
        return "Netz: vertex-connected"
    if "must be assigned to a boundary" in t or "farfield" in t:
        return "Netz: Rand nicht zugeordnet"
    if "bauraum" in t or "baubar" in t:
        return "nicht baubar"
    if "zeitlimit" in t or "timeout" in t:
        return "Zeitlimit"
    if "lizenz" in t or "license" in t:
        return "Lizenz"
    if "netz" in t or "mesh" in t:
        return "Netz: sonstiges"
    return "sonstiges" if t else "ohne Grund"


def _median(werte):
    w = np.array([x for x in werte if x is not None], float)
    w = w[np.isfinite(w)]
    return float(np.median(w)) if w.size else None


def kennzahlen(d: Laufdaten) -> dict:
    ok = d.ok
    cl = np.array([_f(z["cl_nutzbar"]) for z in ok], float)
    cd = np.array([_f(z.get("cd")) for z in ok], float)
    k: dict = {"lauf": d.name, "varianten": len(d.zeilen), "gerechnet": len(ok),
               "fehlerquote_prozent": 100 * (1 - len(ok) / len(d.zeilen)) if d.zeilen else None,
               "generationen": len(d.generationen),
               "zulaessig": sum(1 for z in ok if z.get("zulaessig") == "ja")}
    if len(ok):
        i = int(np.nanargmax(cl))
        k.update(bester=ok[i]["kennung"], bester_cl=float(cl[i]), bester_cd=float(cd[i]),
                 cl_median=float(np.nanmedian(cl)), cd_median=float(np.nanmedian(cd)))
        # Nur Varianten mit nutzbarem Winkel (ruhig, Abstand zur Abloesung)
        nw = [z.get("nutzbarer_winkel") for z in ok]
        if any(x in ("ja", "nein") for x in nw):
            k["ohne_nutzbaren_winkel"] = sum(1 for x in nw if x == "nein")
            echt = [j for j, x in enumerate(nw) if x == "ja"]
            if echt:
                j = max(echt, key=lambda j: cl[j])
                k.update(bester_nutzbar=ok[j]["kennung"], bester_nutzbar_cl=float(cl[j]),
                         bester_nutzbar_cd=float(cd[j]))
    # Verbesserung je Generation (Median und Bestwert)
    k["je_generation"] = []
    bisher = -np.inf
    for g in d.generationen:
        werte = np.array([_f(z["cl_nutzbar"]) for z in ok if int(z["generation"]) == g], float)
        werte = werte[np.isfinite(werte)]
        if werte.size:
            bisher = max(bisher, float(werte.max()))
        k["je_generation"].append({
            "generation": g,
            "n": int(sum(1 for z in d.zeilen if int(z["generation"]) == g)),
            "gerechnet": int(werte.size),
            "cl_median": float(np.median(werte)) if werte.size else None,
            "cl_max": float(werte.max()) if werte.size else None,
            "cl_iqr": float(np.subtract(*np.percentile(werte, [75, 25]))) if werte.size > 1 else None,
            "cd_median": _median([_f(z.get("cd")) for z in ok if int(z["generation"]) == g]),
            "gleitzahl_median": _median([(_f(z["cl_nutzbar"]) or np.nan) / (_f(z.get("cd")) or np.nan)
                                         for z in ok if int(z["generation"]) == g]),
            "bester_bisher": bisher if np.isfinite(bisher) else None,
            "zulaessig": int(sum(1 for z in ok if int(z["generation"]) == g and z.get("zulaessig") == "ja")),
        })
    # Konvergenz der Rechnungen
    res = np.array([_f(z.get("residuum_max")) for z in ok], float)
    res = res[np.isfinite(res)]
    konv = [z.get("konvergiert") for z in ok if z.get("konvergiert") in ("ja", "nein")]
    k["konvergenz"] = {
        "residuum_max_median": float(np.median(res)) if res.size else None,
        "residuum_max_p90": float(np.percentile(res, 90)) if res.size else None,
        "konvergiert_prozent": 100 * konv.count("ja") / len(konv) if konv else None,
        "je_winkel": [],
    }
    # Varianten, die bei KEINEM Winkel ruhig rechnen: ihr c_L ist ein Mittel ueber eine
    # schwingende Stroemung (Phis Regel nimmt dann den Ersatzwinkel)
    mit = [z for z in ok if any(z.get(f"stationaer@{_wt(w)}") in ("ja", "nein") for w in d.winkel)]
    if mit:
        ohne = [z for z in mit if not any(z.get(f"stationaer@{_wt(w)}") == "ja" for w in d.winkel)]
        k["konvergenz"]["ohne_stationaer_prozent"] = 100 * len(ohne) / len(mit)
        k["konvergenz"]["ohne_stationaer_unter_top5"] = sum(
            1 for z in sorted(mit, key=lambda z: -(_f(z["cl_nutzbar"]) or -9))[:5] if z in ohne)
    # Zusammenhaenge ueber den ganzen Lauf
    if len(ok) >= 5:
        from scipy.stats import spearmanr
        gen = np.array([int(z["generation"]) for z in ok], float)
        zus = {}
        for name, a, b in (("cl_generation", gen, cl), ("cd_generation", gen, cd), ("cl_cd", cl, cd)):
            gut = np.isfinite(a) & np.isfinite(b)
            if gut.sum() >= 5:
                r, p = spearmanr(a[gut], b[gut])
                zus[name] = {"rho": float(r), "p": float(p), "n": int(gut.sum())}
        k["zusammenhaenge"] = zus
    for w in d.winkel:
        wt = _wt(w)
        stat = [z.get(f"stationaer@{wt}") for z in ok if z.get(f"stationaer@{wt}") in ("ja", "nein")]
        streu = np.array([(_f(z.get(f"clstreuung@{wt}")) or np.nan) / abs(_f(z.get(f"cl@{wt}")) or np.nan)
                          for z in ok], float) * 100
        streu = streu[np.isfinite(streu)]
        rueck = np.array([_f(z.get(f"rueckstroemung@{wt}")) for z in ok], float)
        rueck = rueck[np.isfinite(rueck)]
        k["konvergenz"]["je_winkel"].append({
            "winkel": w,
            "stationaer_prozent": 100 * stat.count("ja") / len(stat) if stat else None,
            "cl_schwankung_median_prozent": float(np.median(streu)) if streu.size else None,
            "rueckstroemung_median": float(np.median(rueck)) if rueck.size else None,
        })
    dauer = np.array([_f(z.get("dauer_min")) for z in ok], float)
    dauer = dauer[np.isfinite(dauer)]
    k["rechenzeit_median_min"] = float(np.median(dauer)) if dauer.size else None
    # Fehler
    arten: dict[str, int] = {}
    for z in d.zeilen:
        if z["status"] != "ok":
            a = fehler_art(z.get("fehler", ""))
            arten[a] = arten.get(a, 0) + 1
    k["fehler"] = arten
    # Pareto
    if len(ok) >= 2:
        unnutz = np.array([z.get("nutzbarer_winkel") == "nein" for z in ok])
        m = (pareto_maske(np.where(unnutz, -np.inf, cl), cd) & ~unnutz) if (~unnutz).any() \
            else pareto_maske(cl, cd)
        k["pareto_nur_nutzbar"] = bool((~unnutz).any() and unnutz.any())
        k["pareto"] = [ok[i]["kennung"] for i in np.where(m)[0]]
        fr = faustregel(cl, cd, m)
        if fr["grenze_index"] is not None:
            k["faustregel"] = {
                "grenze": fr["grenze"], "ueberschritten": fr["ueberschritten"],
                "bis": ok[fr["grenze_index"]]["kennung"],
                "schritte": [{"von": ok[a]["kennung"], "nach": ok[b]["kennung"],
                              "dcd_dcl": (None if not math.isfinite(s) else s)}
                             for a, b, s in zip(fr["punkte"][:-1], fr["punkte"][1:],
                                                fr["steigungen"])]}
    # Einfluss der Gene
    k["einfluss_cl"] = einfluss(d, "cl_nutzbar")[:10]
    k["einfluss_cd"] = einfluss(d, "cd")[:10]
    # Vielfalt
    try:
        from . import vielfalt
        vf = vielfalt.lesen(d.ordner)
        if vf is not None:
            kz = vielfalt.kennzahlen(vf)
            k["vielfalt"] = [{"generation": z["generation"], "unterschied_prozent": (z["unterschied"] or 0) * 100,
                              "vertreten": z["vertreten"], "startentwuerfe": len(vf.starts)} for z in kz]
            k["stammbaum"] = "echt" if vf.echter_stammbaum else "Naeherung"
    except Exception:                       # noqa: BLE001
        pass
    return k


# ----------------------------------------------------------------------
# Bilder
# ----------------------------------------------------------------------

def _textfarbe(stufe: int = 1) -> str:
    """Textfarbe des aktuellen matplotlib-Stils (im AeroTool Dark oder Light)."""
    import matplotlib
    c = matplotlib.rcParams.get("text.color", "black")
    if stufe == 2:
        return matplotlib.rcParams.get("xtick.color", c)
    return "#1f2328" if c in ("black", "#000000", "k") else c


def _neu(breite=10, hoehe=6):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    fig = Figure(figsize=(breite, hoehe), dpi=150)
    FigureCanvasAgg(fig)
    return fig


def _stil(ax, titel=""):
    ax.set_title(titel, fontsize=10, loc="left")
    ax.tick_params(labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(True, alpha=0.25)


def bild_verlauf(d: Laufdaten, fig) -> None:
    ok = d.ok
    gens = d.generationen
    (a1, a2) = fig.subplots(1, 2)
    for ax, groesse, titel in ((a1, "cl_nutzbar", "Abtrieb c_L (nutzbar) je Generation"),
                               (a2, "cd", "Widerstand c_D je Generation")):
        daten = [[_f(z[groesse]) for z in ok if int(z["generation"]) == g and _f(z.get(groesse)) is not None]
                 for g in gens]
        ax.boxplot([x if x else [np.nan] for x in daten], positions=gens, widths=0.55,
                   patch_artist=True, boxprops={"facecolor": "#dbe6f5", "edgecolor": "#3b6fb6"},
                   medianprops={"color": "#c0504d", "linewidth": 1.5}, flierprops={"markersize": 3})
        for g, x in zip(gens, daten):
            ax.scatter(np.full(len(x), g) + np.random.default_rng(g).uniform(-0.12, 0.12, len(x)), x,
                       s=10, color="#3b6fb6", alpha=0.6, zorder=3)
        _stil(ax, titel)
        ax.set_xlabel("Generation", fontsize=8)
        ax.set_xticks(gens)
    bisher, best = [], -np.inf
    for g in gens:
        x = [_f(z["cl_nutzbar"]) for z in ok if int(z["generation"]) == g]
        if x:
            best = max(best, max(x))
        bisher.append(best if np.isfinite(best) else np.nan)
    a1.plot(gens, bisher, color="#2e8b57", marker="o", linewidth=1.5, label="bester bisher")
    ziel = _f(d.lauf.get("ziel_cl"))
    if ziel:
        a1.axhline(ziel, color="#7f7f7f", linestyle="--", linewidth=1, label=f"Ziel {ziel:g}")
    a1.legend(fontsize=7, frameon=False, loc="lower right")
    fig.suptitle(f"{d.name} – Optimierungsverlauf ({len(ok)} von {len(d.zeilen)} Varianten gerechnet)",
                 fontsize=11, x=0.01, ha="left")
    fig.subplots_adjust(left=0.07, right=0.98, top=0.86, bottom=0.12, wspace=0.25)


def bild_pareto(d: Laufdaten, fig) -> None:
    ok = d.ok
    ax = fig.subplots()
    cl = np.array([_f(z["cl_nutzbar"]) for z in ok], float)
    cd = np.array([_f(z["cd"]) for z in ok], float)
    g = np.array([int(z["generation"]) for z in ok])
    unnutz = np.array([z.get("nutzbarer_winkel") == "nein" for z in ok])
    sc = ax.scatter(cd[~unnutz], cl[~unnutz], c=g[~unnutz], cmap="viridis", s=34, edgecolors="white",
                    linewidths=0.5, zorder=3, vmin=g.min(), vmax=g.max())
    if unnutz.any():
        import matplotlib
        karte = matplotlib.colormaps["viridis"]
        span = max(1, g.max() - g.min())
        ax.scatter(cd[unnutz], cl[unnutz], facecolors="none", s=34, linewidths=1.1, zorder=3,
                   edgecolors=[karte((x - g.min()) / span) for x in g[unnutz]],
                   label="offen: kein Winkel nutzbar (unruhig)")
    # Pareto-Front nur aus Varianten mit nutzbarem Winkel (unruhige zaehlen nicht)
    m = pareto_maske(np.where(unnutz, -np.inf, cl), cd) & ~unnutz if (~unnutz).any() else pareto_maske(cl, cd)
    reihen = np.argsort(cd[m])
    ax.plot(cd[m][reihen], cl[m][reihen], color="#c0504d", linewidth=1.2, zorder=2, label="Pareto-Front (nur nutzbare)")
    # Faustregel dC_D/dC_L <= 3 (24.11.2026): teurere Schritte gestrichelt,
    # der letzte lohnende Punkt mit Ring
    fr = faustregel(cl, cd, m)
    if fr["grenze_index"] is not None:
        teuer = [(a, b) for a, b, s in zip(fr["punkte"][:-1], fr["punkte"][1:], fr["steigungen"])
                 if s > fr["grenze"]]
        for n_t, (a, b) in enumerate(teuer):
            ax.plot([cd[a], cd[b]], [cl[a], cl[b]], color="#7f7f7f", linewidth=2.2, linestyle=(0, (3, 2)),
                    zorder=2.5, label=(f"Schritt mit ΔC_D/ΔC_L > {fr['grenze']:g}" if n_t == 0 else None))
        i = fr["grenze_index"]
        text = ("Faustregel: bis hier lohnt mehr Abtrieb" if fr["ueberschritten"]
                else f"Faustregel: überall ΔC_D/ΔC_L ≤ {fr['grenze']:g}")
        ax.scatter([cd[i]], [cl[i]], s=150, facecolors="none", edgecolors="#c0504d", linewidths=1.6,
                   zorder=4, label=text)
    for i in np.where(m)[0]:
        ax.annotate(ok[i]["kennung"], (cd[i], cl[i]), fontsize=6.5, xytext=(4, 2), textcoords="offset points")
    ziel = _f(d.lauf.get("ziel_cl"))
    if ziel:
        ax.axhline(ziel, color="#7f7f7f", linestyle="--", linewidth=1, label=f"Ziel c_L {ziel:g}")
    cb = fig.colorbar(sc, ax=ax, pad=0.01)
    cb.set_label("Generation", fontsize=8)
    _stil(ax, f"{d.name} – Abtrieb über Widerstand")
    ax.set_xlabel("c_D", fontsize=8)
    ax.set_ylabel("c_L (nutzbar)", fontsize=8)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    fig.subplots_adjust(left=0.08, right=0.98, top=0.92, bottom=0.10)


def bild_einfluss(d: Laufdaten, fig, anzahl: int = 15) -> None:
    e_cl = {e["gen"]: e for e in einfluss(d, "cl_nutzbar")}
    e_cd = {e["gen"]: e for e in einfluss(d, "cd")}
    gene = sorted(set(e_cl) | set(e_cd), key=lambda g: -abs(e_cl.get(g, {"rho": 0})["rho"]))[:anzahl]
    ax = fig.subplots()
    y = np.arange(len(gene))[::-1]
    for versatz, quelle, farbe, name in ((0.2, e_cl, "#3b6fb6", "mit c_L"), (-0.2, e_cd, "#c0504d", "mit c_D")):
        r = [quelle.get(g, {"rho": 0})["rho"] for g in gene]
        p = [quelle.get(g, {"q": 1}).get("q", 1) for g in gene]
        balken = ax.barh(y + versatz, r, height=0.38, color=farbe, label=name)
        for b, pw in zip(balken, p):
            if pw < 0.05:
                ax.text(b.get_width() + (0.02 if b.get_width() >= 0 else -0.02), b.get_y() + b.get_height() / 2,
                        "*", va="center", ha="left" if b.get_width() >= 0 else "right", fontsize=9)
    ax.set_yticks(y)
    ax.set_yticklabels([kurzer_gen_name(g) for g in gene], fontsize=7)
    ax.axvline(0, color="#7f7f7f", linewidth=0.8)
    ax.set_xlim(-1, 1)
    n = len(d.ok)
    _stil(ax, f"{d.name} – Einfluss der Gene (Rangkorrelation nach Spearman, n = {n})")
    ax.set_xlabel("ρ  (−1 = je größer das Gen, desto kleiner der Wert; +1 = desto größer)", fontsize=8)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    fig.text(0.01, 0.01, "* = q < 0,05 (p-Wert nach Benjamini-Hochberg für viele Gene korrigiert). Bei wenigen Varianten nur "
             "Hinweise; Korrelation heißt nicht Ursache (Gene ändern sich im GA gemeinsam).", fontsize=6.5, color=_textfarbe(2))
    fig.subplots_adjust(left=0.30, right=0.98, top=0.93, bottom=0.12)


def _verlaeufe(d: Laufdaten, kette: str, groesse: str = "cl"):
    """Alle Verlaeufe einer Kette (AOA_01 ...) aus Daten/verlauf_<groesse>_<kette>.csv."""
    aus = []
    for z in d.ok:
        ordner = Path(z.get("lauf_ordner", "")) / "02_Prozessdateien" / "01_Varianten" / z.get("candidate_id", "")
        for datei in (ordner / "Daten" / f"verlauf_{groesse}_{kette}.csv",
                      ordner / f"verlauf_{groesse}_{kette}.csv"):
            if datei.exists():
                xs, ys = [], []
                try:
                    with open(datei, encoding="utf-8-sig", newline="") as f:
                        for zeile in csv.reader(f):
                            try:
                                xs.append(float(zeile[0]))
                                ys.append(float(zeile[1]))
                            except (ValueError, IndexError):
                                continue
                except OSError:
                    break
                if xs:
                    aus.append((z, np.array(xs), np.array(ys)))
                break
    return aus


def bild_konvergenz(d: Laufdaten, fig) -> bool:
    """Konvergenz der CFD-Rechnungen. Rueckgabe: ob Verlaufsdateien gezeichnet wurden."""
    ok = d.ok
    axs = fig.subplots(2, 2)
    # (a) Residuen am Ende
    ax = axs[0, 0]
    res = np.array([_f(z.get("residuum_max")) for z in ok], float)
    res = res[np.isfinite(res) & (res > 0)]
    if res.size:
        ax.hist(np.log10(res), bins=min(20, max(5, res.size // 2)), color="#3b6fb6", alpha=0.8)
        ax.set_xlabel("log10(größtes Residuum am Ende)", fontsize=8)
    _stil(ax, "Residuen am Ende der Rechnung")
    # (b) Schwankung von c_L je Winkel
    ax = axs[0, 1]
    winkel = d.winkel
    streu = []
    for w in winkel:
        wt = _wt(w)
        x = [100 * (_f(z.get(f"clstreuung@{wt}")) or np.nan) / abs(_f(z.get(f"cl@{wt}")) or np.nan) for z in ok]
        streu.append([v for v in x if np.isfinite(v)] or [np.nan])
    if winkel:
        ax.boxplot(streu, positions=range(len(winkel)), widths=0.5, patch_artist=True,
                   boxprops={"facecolor": "#f4dcdb", "edgecolor": "#c0504d"}, medianprops={"color": _textfarbe()})
        ax.set_xticks(range(len(winkel)))
        ax.set_xticklabels([f"{_wt(w)}°" for w in winkel], fontsize=8)
        ax.set_ylabel("Schwankung c_L in %", fontsize=8)
    _stil(ax, "Wie unruhig ist c_L am Ende? (Std.-abw. / Mittel)")
    # (c) ruhige Rechnungen je Winkel
    ax = axs[1, 0]
    anteile = []
    for w in winkel:
        st = [z.get(f"stationaer@{_wt(w)}") for z in ok if z.get(f"stationaer@{_wt(w)}") in ("ja", "nein")]
        anteile.append(100 * st.count("ja") / len(st) if st else np.nan)
    if winkel:
        ax.bar(range(len(winkel)), anteile, color="#2e8b57", alpha=0.8)
        for i, a in enumerate(anteile):
            if np.isfinite(a):
                ax.text(i, a + 2, f"{a:.0f} %", ha="center", fontsize=8)
        ax.set_xticks(range(len(winkel)))
        ax.set_xticklabels([f"{_wt(w)}°" for w in winkel], fontsize=8)
        ax.set_ylim(0, 110)
        ax.set_ylabel("Anteil ruhig (stationär)", fontsize=8)
    _stil(ax, "Stationäre Rechnungen je Anstellwinkel")
    # (d) Verlaeufe (wenn da), sonst Rechenzeit
    ax = axs[1, 1]
    gezeichnet = False
    if winkel:
        mitte = min(range(len(winkel)), key=lambda i: abs(winkel[i]))
        vl = _verlaeufe(d, f"AOA_{mitte + 1:02d}")
        for z, xs, ys in vl:
            ende = np.mean(ys[-max(1, len(ys) // 4):])
            ax.plot(xs, ys / ende if ende else ys, linewidth=0.6, alpha=0.5)
        if vl:
            gezeichnet = True
            ax.set_ylim(0.8, 1.2)
            ax.set_xlabel("Iteration", fontsize=8)
            ax.set_ylabel("c_L / Endwert", fontsize=8)
            _stil(ax, f"Alle c_L-Verläufe bei {_wt(winkel[mitte])}° (n = {len(vl)})")
    if not gezeichnet:
        dauer = np.array([_f(z.get("dauer_min")) for z in ok], float)
        dauer = dauer[np.isfinite(dauer)]
        if dauer.size:
            ax.hist(dauer, bins=min(15, max(5, dauer.size // 2)), color="#8064a2", alpha=0.8)
            ax.set_xlabel("Rechenzeit je Variante in min", fontsize=8)
        _stil(ax, "Rechenzeit (Verlaufsdateien nicht gefunden)")
    fig.suptitle(f"{d.name} – Konvergenz der Strömungsrechnungen", fontsize=11, x=0.01, ha="left")
    fig.subplots_adjust(left=0.07, right=0.98, top=0.90, bottom=0.08, hspace=0.45, wspace=0.25)
    return gezeichnet


def bild_abloesung(d: Laufdaten, fig) -> None:
    ok = d.ok
    a1, a2 = fig.subplots(1, 2)
    winkel = d.winkel
    gmax = max(d.generationen) if d.generationen else 1
    import matplotlib
    karte = matplotlib.colormaps["viridis"]
    for z in ok:
        ys = [_f(z.get(f"cl@{_wt(w)}")) for w in winkel]
        if sum(y is not None for y in ys) >= 2:
            a1.plot(winkel, [np.nan if y is None else y for y in ys], marker="o", markersize=3, linewidth=0.8,
                    alpha=0.7, color=karte(int(z["generation"]) / max(1, gmax)))
    _stil(a1, "c_L über dem Anstellwinkel (Farbe = Generation)")
    a1.set_xlabel("Anstellwinkel in °", fontsize=8)
    a1.set_ylabel("c_L", fontsize=8)
    rueck = [[_f(z.get(f"rueckstroemung@{_wt(w)}")) for z in ok if _f(z.get(f"rueckstroemung@{_wt(w)}")) is not None]
             for w in winkel]
    if any(rueck):
        a2.boxplot([np.array(r) * 100 if r else [np.nan] for r in rueck], positions=range(len(winkel)),
                   widths=0.5, patch_artist=True, boxprops={"facecolor": "#f4dcdb", "edgecolor": "#c0504d"},
                   medianprops={"color": _textfarbe()})
        a2.set_xticks(range(len(winkel)))
        a2.set_xticklabels([f"{_wt(w)}°" for w in winkel], fontsize=8)
        a2.set_ylabel("Anteil der Wand mit Rückströmung in %", fontsize=8)
    _stil(a2, "Rückströmung je Anstellwinkel")
    fig.suptitle(f"{d.name} – Ablösung", fontsize=11, x=0.01, ha="left")
    fig.subplots_adjust(left=0.07, right=0.98, top=0.88, bottom=0.12, wspace=0.25)


def bild_vergleich(alle: list[Laufdaten], kz: list[dict], fig) -> None:
    axs = fig.subplots(1, 3)
    namen = [k["lauf"].split(" / ")[0].replace("Frontfluegel_", "")[:28] for k in kz]
    x = np.arange(len(kz))
    axs[0].bar(x, [k.get("bester_cl") or 0 for k in kz], color="#3b6fb6")
    _stil(axs[0], "bester c_L (nutzbar)")
    axs[1].bar(x, [k.get("fehlerquote_prozent") or 0 for k in kz], color="#c0504d")
    _stil(axs[1], "Fehlerquote in %")
    ende = [(k.get("vielfalt") or [{}])[-1].get("unterschied_prozent", 0) for k in kz]
    axs[2].bar(x, ende, color="#2e8b57")
    _stil(axs[2], "Vielfalt in der letzten Generation in %")
    for ax in axs:
        ax.set_xticks(x)
        ax.set_xticklabels(namen, rotation=30, ha="right", fontsize=7)
    fig.subplots_adjust(left=0.05, right=0.99, top=0.90, bottom=0.30, wspace=0.3)


# ----------------------------------------------------------------------
# Bericht
# ----------------------------------------------------------------------

def _z(w, stellen=3):
    if w is None or (isinstance(w, float) and not math.isfinite(w)):
        return "–"
    if isinstance(w, float):
        return f"{w:.{stellen}f}".replace(".", ",")
    return str(w)


def bericht(alle: list[Laufdaten], kz: list[dict], bilder: dict[str, list[str]]) -> str:
    t = [f"# Statistische Auswertung – {datetime.now():%d.%m.%Y %H:%M}", ""]
    if len(kz) > 1:
        t += ["## Vergleich der Läufe", "",
              "| Lauf | Varianten | gerechnet | Fehlerquote | bester c_L | c_D dazu | Vielfalt Ende | konvergiert |",
              "|---|---|---|---|---|---|---|---|"]
        for k in kz:
            vf = (k.get("vielfalt") or [{}])[-1].get("unterschied_prozent")
            t.append(f"| {k['lauf']} | {k['varianten']} | {k['gerechnet']} | {_z(k.get('fehlerquote_prozent'), 0)} % "
                     f"| {_z(k.get('bester_cl'))} | {_z(k.get('bester_cd'))} | {_z(vf, 0)} % "
                     f"| {_z(k['konvergenz'].get('konvergiert_prozent'), 0)} % |")
        t += ["", "![Vergleich](vergleich.png)", ""]
    for d, k in zip(alle, kz):
        t += [f"## {d.name}", "",
              f"- Varianten: {k['varianten']}, gerechnet: {k['gerechnet']}, Fehlerquote "
              f"{_z(k.get('fehlerquote_prozent'), 0)} %, zulässig: {k['zulaessig']}",
              f"- Bester: {k.get('bester', '–')} mit c_L = {_z(k.get('bester_cl'))}, c_D = {_z(k.get('bester_cd'))}; "
              f"Median aller gerechneten: c_L = {_z(k.get('cl_median'))}, c_D = {_z(k.get('cd_median'))}",
              f"- Rechenzeit je Variante (Median): {_z(k.get('rechenzeit_median_min'), 0)} min"]
        if k.get("ohne_nutzbaren_winkel") is not None:
            t += [f"- Ohne nutzbaren Winkel (alle Winkel unruhig oder hinter der Ablösegrenze): "
                  f"{k['ohne_nutzbaren_winkel']} von {k['gerechnet']}; bester MIT nutzbarem Winkel: "
                  f"{k.get('bester_nutzbar', '–')} mit c_L = {_z(k.get('bester_nutzbar_cl'))}, "
                  f"c_D = {_z(k.get('bester_nutzbar_cd'))}"]
        t += ["",
              "### Optimierungsverlauf", "",
              "| Generation | Varianten | gerechnet | c_L Median | c_L max | Streuung (IQR) | bester bisher | c_D Median "
              "| Gleitzahl Median | zulässig |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for g in k["je_generation"]:
            t.append(f"| {g['generation']} | {g['n']} | {g['gerechnet']} | {_z(g['cl_median'])} | {_z(g['cl_max'])} "
                     f"| {_z(g['cl_iqr'])} | {_z(g['bester_bisher'])} | {_z(g.get('cd_median'))} "
                     f"| {_z(g.get('gleitzahl_median'), 1)} | {g['zulaessig']} |")
        zus = k.get("zusammenhaenge", {})
        namen_z = {"cl_generation": "c_L mit der Generation", "cd_generation": "c_D mit der Generation",
                   "cl_cd": "c_L mit c_D"}
        if zus:
            t += ["", "Zusammenhänge (Spearman): " + "; ".join(
                f"{namen_z[n]} ρ = {_z(v['rho'], 2)} (p = {_z(v['p'], 3)})" for n, v in zus.items())]
        t += [""]
        if k.get("vielfalt"):
            t += ["### Vielfalt" + (" (Näherung ohne Stammbaum)" if k.get("stammbaum") != "echt" else ""), "",
                  "| Generation | Unterschied der Varianten | vertretene Startentwürfe |", "|---|---|---|"]
            for v in k["vielfalt"]:
                t.append(f"| {v['generation']} | {_z(v['unterschied_prozent'], 0)} % | {v['vertreten']} von "
                         f"{v['startentwuerfe']} |")
            t += [""]
        kv = k["konvergenz"]
        t += ["### Konvergenz der Rechnungen", "",
              f"- Größtes Residuum am Ende: Median {_z(kv.get('residuum_max_median'), 3)}, "
              f"90 % der Rechnungen unter {_z(kv.get('residuum_max_p90'), 3)}",
              f"- Konvergiert nach Residuen: {_z(kv.get('konvergiert_prozent'), 0)} %",
              f"- Bei keinem Winkel ruhig (stationär): {_z(kv.get('ohne_stationaer_prozent'), 0)} % der Varianten"
              + (f", davon {kv['ohne_stationaer_unter_top5']} unter den 5 besten"
                 if kv.get("ohne_stationaer_unter_top5") is not None else ""), "",
              "| Winkel | ruhig (stationär) | Schwankung c_L (Median) | Rückströmung (Median) |", "|---|---|---|---|"]
        for w in kv["je_winkel"]:
            t.append(f"| {_wt(w['winkel'])}° | {_z(w['stationaer_prozent'], 0)} % "
                     f"| {_z(w['cl_schwankung_median_prozent'], 2)} % | {_z(w['rueckstroemung_median'], 3)} |")
        t += [""]
        for titel, schl in (("Einfluss der Gene auf c_L", "einfluss_cl"), ("Einfluss der Gene auf c_D", "einfluss_cd")):
            if k.get(schl):
                t += [f"### {titel} (Spearman, die 10 stärksten)", "", "| Gen | ρ | p | q (korrigiert) | n |", "|---|---|---|---|---|"]
                for e in k[schl]:
                    t.append(f"| {kurzer_gen_name(e['gen'])} | {_z(e['rho'], 2)} | {_z(e['p'], 3)} | {_z(e.get('q'), 3)} | {e['n']} |")
                t += [""]
        if k.get("fehler"):
            t += ["### Fehlgeschlagene Varianten", ""] + [f"- {a}: {n}" for a, n in k["fehler"].items()] + [""]
        if k.get("pareto"):
            t += ["- Pareto-Front (nicht übertroffen in c_L und c_D"
                  + (", nur Varianten mit nutzbarem Winkel" if k.get("pareto_nur_nutzbar") else "")
                  + f"): {', '.join(k['pareto'])}", ""]
        fr = k.get("faustregel")
        if fr:
            if fr["ueberschritten"]:
                t.append(f"- Faustregel ΔC_D/ΔC_L ≤ {fr['grenze']:g} (de Wilde 2021): mehr Abtrieb lohnt "
                         f"entlang der Front bis {fr['bis']}; danach kostet ein Schritt mehr Widerstand.")
            else:
                t.append(f"- Faustregel ΔC_D/ΔC_L ≤ {fr['grenze']:g} (de Wilde 2021): auf der ganzen Front "
                         f"lohnt mehr Abtrieb (bis {fr['bis']}).")
            t.append("  Schritte: " + "; ".join(
                f"{s['von']}→{s['nach']}: {_z(s['dcd_dcl'], 2) if s['dcd_dcl'] is not None else '∞'}"
                for s in fr["schritte"]))
            t += ["  Die Regel gilt fürs ganze Auto; für den Frontflügel allein ist sie eine Orientierung.", ""]
        t += [f"![{b}]({b})" for b in bilder.get(d.name, [])] + [""]
    t += ["---", "Hinweise: Spearman-ρ misst einen gleichsinnigen Zusammenhang (−1 … +1). p < 0,05 heißt: "
          "bei dieser Stichprobe wäre ein so starker Zusammenhang durch Zufall unwahrscheinlich. q ist p, korrigiert "
          "nach Benjamini-Hochberg, weil viele Gene auf einmal geprüft werden. Wichtig: Der GA verändert viele Gene "
          "gemeinsam in Richtung der Besten. Dadurch hängen späte Generationen in fast allen Genen mit c_L zusammen, "
          "auch wenn ein Gen selbst keine Wirkung hat. Die Werte sind daher Hinweise, keine Beweise. Ursachen klärt "
          "erst die Gen-Sperre (ein Gen ändern, alle anderen fest)."]
    return "\n".join(t) + "\n"


def als_html(md: str, titel: str = "Statistische Auswertung", stil: str | None = None) -> str:
    """Kleiner Umsetzer fuer genau das Markdown aus bericht() (Doppelklick im Explorer)."""
    import html
    aus, tabelle, liste = [], False, False

    def text(t):
        t = html.escape(t)
        return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1">', t)

    for z in md.splitlines():
        if z.startswith("|"):
            zellen = [c.strip() for c in z.strip("|").split("|")]
            if set("".join(zellen)) <= set("-"):
                continue
            if not tabelle:
                aus.append("<table>")
                aus.append("<tr>" + "".join(f"<th>{text(c)}</th>" for c in zellen) + "</tr>")
                tabelle = True
                continue
            aus.append("<tr>" + "".join(f"<td>{text(c)}</td>" for c in zellen) + "</tr>")
            continue
        if tabelle:
            aus.append("</table>")
            tabelle = False
        if z.startswith("- "):
            if not liste:
                aus.append("<ul>")
                liste = True
            aus.append(f"<li>{text(z[2:])}</li>")
            continue
        if liste:
            aus.append("</ul>")
            liste = False
        m = re.match(r"(#+) (.*)", z)
        if m:
            n = len(m.group(1))
            aus.append(f"<h{n}>{text(m.group(2))}</h{n}>")
        elif z.strip() == "---":
            aus.append("<hr>")
        elif z.strip():
            aus.append(f"<p>{text(z)}</p>")
    if tabelle:
        aus.append("</table>")
    if liste:
        aus.append("</ul>")
    stil = stil if stil is not None else ("body{font-family:Segoe UI,Arial,sans-serif;max-width:1150px;margin:24px auto;color:#1f2328;"
            "line-height:1.45}table{border-collapse:collapse;margin:8px 0 16px}td,th{border:1px solid #d0d7de;"
            "padding:3px 8px;font-size:13px;text-align:right}th{background:#f3f5f7}td:first-child,th:first-child"
            "{text-align:left}img{max-width:100%;border:1px solid #eee;margin:8px 0}h2{border-bottom:2px solid "
            "#3b6fb6;padding-bottom:3px;margin-top:36px}p{font-size:14px}li{font-size:14px}")
    return (f"<!DOCTYPE html><html lang=\"de\"><head><meta charset=\"utf-8\"><title>{html.escape(titel)}</title>"
            f"<style>{stil}</style></head><body>\n" + "\n".join(aus) + "\n</body></html>\n")


def _datei(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")


def auswerten(ordner_liste: list[Path], ziel: Path, namen: list[str] | None = None, melden=print) -> dict:
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    alle = []
    for i, o in enumerate(ordner_liste):
        d = laden(Path(o), (namen[i] if namen and i < len(namen) else ""))
        if d.zeilen:
            alle.append(d)
            melden(f"  {d.name}: {len(d.zeilen)} Varianten")
    if not namen:                           # kurz: nur der Projektname, wenn eindeutig
        kurz = [d.name.split(" / ")[0] for d in alle]
        for d, k in zip(alle, kurz):
            if kurz.count(k) == 1:
                d.name = k
    kz, bilder = [], {}
    for d in alle:
        k = kennzahlen(d)
        kz.append(k)
        vorsilbe = _datei(d.name)
        liste = []
        for art, fn, groesse in (("verlauf", bild_verlauf, (12, 5)), ("pareto", bild_pareto, (9, 6)),
                                 ("einfluss", bild_einfluss, (10, 7)), ("konvergenz", bild_konvergenz, (12, 8)),
                                 ("abloesung", bild_abloesung, (12, 5))):
            fig = _neu(*groesse)
            try:
                fn(d, fig)
            except Exception as fehler:     # noqa: BLE001 - ein Bild darf nicht alles stoppen
                melden(f"  [!!] {d.name} {art}: {fehler}")
                continue
            datei = f"{vorsilbe}_{art}.png"
            fig.savefig(ziel / datei)
            liste.append(datei)
        try:
            from . import vielfalt
            vf = vielfalt.lesen(d.ordner)
            if vf is not None:
                fig = _neu(12, 7)
                vielfalt.figur(vf, fig)
                fig.savefig(ziel / f"{vorsilbe}_vielfalt.png")
                liste.append(f"{vorsilbe}_vielfalt.png")
        except Exception as fehler:         # noqa: BLE001
            melden(f"  [!!] {d.name} vielfalt: {fehler}")
        bilder[d.name] = liste
    if len(alle) > 1:
        fig = _neu(12, 4.5)
        bild_vergleich(alle, kz, fig)
        fig.savefig(ziel / "vergleich.png")
    md = bericht(alle, kz, bilder)
    (ziel / "statistik.md").write_text(md, encoding="utf-8")
    (ziel / "Statistik.html").write_text(als_html(md), encoding="utf-8")
    (ziel / "kennzahlen.json").write_text(json.dumps(kz, ensure_ascii=False, indent=1, default=float),
                                          encoding="utf-8")
    return {"laeufe": len(alle), "ziel": ziel, "kennzahlen": kz}
