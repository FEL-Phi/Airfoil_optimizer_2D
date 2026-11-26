"""
Unruhe besser bewerten (V4, Entscheidung Marco 23.11.2026).

Bisher galt ein Winkel als "unruhig" und damit nicht nutzbar, sobald Cl oder
Cd am Ende der Rechnung um mehr als 5 % (Standardabweichung / Mittel)
schwanken. In Lauf v5 waren so 77 % der Entwuerfe ohne nutzbaren Winkel.
Nahe am Abtriebsmaximum ist leichte Unruhe aber echte Physik: Wirbel an der
Hinterkante, ein flatternder Nachlauf. Solche Rechnungen pendeln sich nach
einigen Perioden auf eine wiederholbare Schwingung ein, und deren Mittelwert
ist aussagekraeftig (Literatur in Kapitel 7, Quellen [75, 79, 88]).

Dieses Modul liest die Verlaeufe von Cl und Cd, die das Makro je Winkel
ohnehin ablegt (verlauf_cl.csv, verlauf_cl_AOA_01.csv, ...), und teilt jeden
Winkel in eine von drei Klassen ein:

  ruhig       wie bisher: Schwankung hoechstens schwankung_max (5 %)
  periodisch  schwingt, aber gleichmaessig: mindestens PERIODEN_MIN ganze
              Schwingungen im Fenster, und die Mittelwerte der einzelnen
              Schwingungen liegen hoechstens DRIFT_MAX auseinander. Der
              Mittelwert ueber ganze Schwingungen ist dann brauchbar.
              Nutzbar nur, wenn die Spanne (groesster minus kleinster Wert,
              bezogen auf den Mittelwert) hoechstens SPANNE_MAX betraegt.
  driftend    wandert noch oder schwingt unregelmaessig - nicht brauchbar

Zusaetzlich: Wie viele Groessenordnungen (Dekaden) sind die Residuen
gefallen? Die ASME-Richtlinie (Celik et al. 2008) verlangt 3 bis 4. Das wird
nur angezeigt, nicht bewertet, bis Phi eine Schwelle nennt.

WICHTIG - vorlaeufige Schwellen: DRIFT_MAX, SPANNE_MAX und PERIODEN_MIN sind
Startwerte. Test B3/B4 (laengere Rechnung, URANS) zeigt, ob sie passen.
Sie stehen in der Laufkonfiguration (unruhe_*), damit sie sich ohne
Code-Aenderung anpassen lassen.

Alles hier rechnet nur mit Dateien im Kandidatenordner (oder in Daten/) -
es geht deshalb auch nachtraeglich fuer alte Laeufe
(tools/unruhe_nachrechnen.py).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Startwerte (vorlaeufig, siehe Modulkopf)
FENSTER = 2000          # so viele Iterationen am Ende (Schwingungen bis ~700 Iterationen Periode, V20)
PERIODEN_MIN = 2        # mindestens so viele ganze Schwingungen
DRIFT_MAX = 0.01        # Mittel je Schwingung hoechstens 1 % auseinander
SPANNE_MAX = 0.20       # periodisch nutzbar bis 20 % Spanne (Spitze-Spitze)
HYSTERESE = 0.25        # Kreuzung erst, wenn 0,25 Standardabweichungen ueber/unter dem Mittel

KLASSEN = ("ruhig", "periodisch", "driftend")


@dataclass
class Kennwerte:
    """Was ein Verlauf am Ende der Rechnung tut."""
    mittel: float               # Mittel ueber das Fenster
    streuung: float             # Standardabweichung / |Mittel|
    spanne: float               # (max - min) / |Mittel|
    perioden: int               # ganze Schwingungen im Fenster
    perioden_mittel: float      # Mittel ueber ganze Schwingungen (sonst = mittel)
    drift: float                # (max - min) der Mittel je Schwingung / |Mittel|; nan ohne 2 Perioden
    werte: int                  # Anzahl Werte im Fenster


def verlauf_lesen(datei: Path) -> tuple[np.ndarray, np.ndarray]:
    """CSV wie vom Makro (erste Spalte Iteration, letzte Spalte Wert)."""
    it, w = [], []
    with open(datei, encoding="utf-8", errors="replace") as f:
        for zeile in f:
            teile = re.split(r"[,;\t]", zeile.strip())
            if len(teile) < 2:
                continue
            try:
                i = float(teile[0].strip().strip('"'))
                v = float(teile[-1].strip().strip('"'))
            except ValueError:
                continue
            it.append(i)
            w.append(v)
    return np.asarray(it, dtype=float), np.asarray(w, dtype=float)


def _fenster(it: np.ndarray, w: np.ndarray, fenster: int) -> np.ndarray:
    if len(it) == 0:
        return w
    grenze = it[-1] - float(fenster)
    return w[it > grenze]


def kennwerte(it: np.ndarray, w: np.ndarray, fenster: int = FENSTER) -> Kennwerte | None:
    """Kennwerte der letzten 'fenster' Iterationen. None ohne Werte."""
    x = _fenster(np.asarray(it, dtype=float), np.asarray(w, dtype=float), fenster)
    if len(x) < 4:
        return None
    m = float(np.mean(x))
    bezug = max(abs(m), 1e-12)
    s = float(np.std(x))
    spanne = float(np.ptp(x)) / bezug
    # Aufwaerts-Kreuzungen mit Hysterese: erst unter m - h, dann ueber m + h
    h = HYSTERESE * s
    hoch = []
    unten = False
    for i, v in enumerate(x):
        if v < m - h:
            unten = True
        elif v > m + h and unten:
            hoch.append(i)
            unten = False
    perioden = max(0, len(hoch) - 1)
    if perioden >= 1:
        abschnitt = x[hoch[0]:hoch[-1]]
        p_mittel = float(np.mean(abschnitt)) if len(abschnitt) else m
    else:
        p_mittel = m
    if perioden >= 2:
        je = [float(np.mean(x[a:b])) for a, b in zip(hoch, hoch[1:]) if b > a]
        drift = (max(je) - min(je)) / bezug
    else:
        drift = float("nan")
    return Kennwerte(m, s / bezug, spanne, perioden, p_mittel, drift, len(x))


def klasse(cl: Kennwerte | None, cd: Kennwerte | None, schwankung_max: float | None = 0.05,
           drift_max: float = DRIFT_MAX, perioden_min: int = PERIODEN_MIN) -> str:
    """ruhig / periodisch / driftend aus den Kennwerten von Cl und Cd."""
    if cl is None or cd is None:
        return "driftend"
    grenze = 0.05 if schwankung_max is None else float(schwankung_max)
    if cl.streuung <= grenze and cd.streuung <= grenze:
        return "ruhig"
    for k in (cl, cd):
        # eine Groesse, die selbst ruhig ist, muss nicht schwingen
        if k.streuung <= grenze:
            continue
        if k.perioden < perioden_min or math.isnan(k.drift) or k.drift > drift_max:
            return "driftend"
    return "periodisch"


def residuen_abfall(datei: Path) -> float | None:
    """Wie viele Dekaden die Residuen gefallen sind (kleinster Wert ueber alle
    Gleichungen): log10(groesster Wert der ersten 100 Iterationen /
    Median der letzten 100). None ohne Datei oder Werte."""
    try:
        zeilen = Path(datei).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if len(zeilen) < 3:
        return None
    namen = re.split(r"[,;\t]", zeilen[0])
    spalten: list[list[float]] = [[] for _ in namen]
    iterationen = []
    for z in zeilen[1:]:
        teile = re.split(r"[,;\t]", z)
        if len(teile) != len(namen):
            continue
        try:
            iterationen.append(float(teile[0].strip().strip('"')))
        except ValueError:
            continue
        for j in range(1, len(namen)):
            try:
                spalten[j].append(float(teile[j].strip().strip('"')))
            except ValueError:
                spalten[j].append(float("nan"))
    if not iterationen:
        return None
    it = np.asarray(iterationen)
    dekaden = []
    for j in range(1, len(namen)):
        v = np.asarray(spalten[j], dtype=float)
        if len(v) != len(it) or not np.any(np.isfinite(v)):
            continue
        anfang = v[it <= it[0] + 100]
        ende = v[it > it[-1] - 100]
        anfang, ende = anfang[np.isfinite(anfang) & (anfang > 0)], ende[np.isfinite(ende) & (ende > 0)]
        if len(anfang) == 0 or len(ende) == 0:
            continue
        dekaden.append(math.log10(float(np.max(anfang)) / float(np.median(ende))))
    return min(dekaden) if dekaden else None


def _datei(ordner: Path, name: str) -> Path | None:
    for d in (ordner / name, ordner / "Daten" / name):
        if d.exists():
            return d
    return None


def verlauf_dateien(ordner: Path, nummer: int, winkel: float, alle_winkel: list[float]) -> tuple:
    """(Cl-Datei, Cd-Datei) der Konfiguration 'nummer' (1, 2, ...).

    Neue Basis (Makro seit V18): jede Konfiguration hat ihre eigene Kette
    _AOA_01, _AOA_02, ... in der Reihenfolge der Winkel. Alte Basis: 0 Grad
    rechnet die Master-Kette (verlauf_cl.csv), die anderen der Reihe nach
    _AOA_1, _AOA_2, ... (ohne fuehrende Null)."""
    ordner = Path(ordner)
    neu_cl, neu_cd = (_datei(ordner, f"verlauf_c{g}_AOA_{nummer:02d}.csv") for g in "ld")
    if neu_cl and neu_cd:
        return neu_cl, neu_cd
    if abs(winkel) < 1e-9:
        return _datei(ordner, "verlauf_cl.csv"), _datei(ordner, "verlauf_cd.csv")
    weitere = 0
    master = False
    for i, w in enumerate(alle_winkel, start=1):
        if not master and abs(w) < 1e-9:
            master = True
            continue
        weitere += 1
        if i == nummer:
            return (_datei(ordner, f"verlauf_cl_AOA_{weitere}.csv"),
                    _datei(ordner, f"verlauf_cd_AOA_{weitere}.csv"))
    return None, None


def _f(x) -> str:
    return "nan" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.6g}"


def ergaenzen(ordner: Path, werte: dict, schwankung_max: float | None = 0.05,
              drift_max: float = DRIFT_MAX, perioden_min: int = PERIODEN_MIN,
              spanne_max: float = SPANNE_MAX, fenster: int = FENSTER) -> dict:
    """Die Werte einer ERGEBNIS.txt um die Unruhe-Klassen ergaenzen.

    Je Konfiguration i (konfig_i_...): unruhe (Klasse), unruhe_nutzbar
    (ja/nein), cl_spanne, cd_spanne, cl_drift, cd_drift, perioden. Fuer
    "periodisch" werden abtrieb/widerstand/cl/cd durch das Mittel ueber ganze
    Schwingungen ersetzt (die Makro-Werte bleiben als *_makro stehen).
    Dazu fuer die ganze Rechnung residuen_abfall_dekaden.
    Ohne Verlaufsdateien (z. B. Panelverfahren): unveraendert.
    """
    neu = dict(werte)
    ordner = Path(ordner)
    try:
        anzahl = int(werte.get("sweep_konfigurationen", 0))
    except (TypeError, ValueError):
        anzahl = 0
    alle = []
    for i in range(1, anzahl + 1):
        try:
            alle.append(float(werte.get(f"konfig_{i}_winkel_grad", 0.0)))
        except (TypeError, ValueError):
            alle.append(0.0)
    for i in range(1, anzahl + 1):
        p = f"konfig_{i}_"
        if str(werte.get(p + "status", "")).lower() != "ok":
            continue
        if str(werte.get(p + "stationaer", "")).lower() == "ja":
            # Das Makro hat den Winkel schon als ruhig erkannt (Abbruch nach
            # Standardabweichung oder kleine Schwankung) - nichts zu tun. Das
            # Fenster hier koennte sonst noch den Anlauf der Rechnung enthalten.
            neu[p + "unruhe"] = "ruhig"
            neu[p + "unruhe_nutzbar"] = "ja"
            continue
        d_cl, d_cd = verlauf_dateien(ordner, i, alle[i - 1], alle)
        if d_cl is None or d_cd is None:
            continue
        try:
            k_cl = kennwerte(*verlauf_lesen(d_cl), fenster=fenster)
            k_cd = kennwerte(*verlauf_lesen(d_cd), fenster=fenster)
        except OSError:
            continue
        if k_cl is None or k_cd is None:
            continue
        kl = klasse(k_cl, k_cd, schwankung_max, drift_max, perioden_min)
        nutzbar = kl == "ruhig" or (kl == "periodisch" and k_cl.spanne <= spanne_max
                                    and k_cd.spanne <= spanne_max)
        neu[p + "unruhe"] = kl
        neu[p + "unruhe_nutzbar"] = "ja" if nutzbar else "nein"
        neu[p + "cl_spanne"] = round(k_cl.spanne, 6)
        neu[p + "cd_spanne"] = round(k_cd.spanne, 6)
        neu[p + "cl_drift"] = _f(k_cl.drift)
        neu[p + "cd_drift"] = _f(k_cd.drift)
        neu[p + "perioden"] = min(k_cl.perioden, k_cd.perioden) if kl == "periodisch" \
            else max(k_cl.perioden, k_cd.perioden)
        if kl == "periodisch":
            for name in ("abtrieb", "widerstand", "cl", "cd"):
                if p + name in werte:
                    neu[p + name + "_makro"] = werte[p + name]
            neu[p + "cl"] = round(k_cl.perioden_mittel, 8)
            neu[p + "cd"] = round(k_cd.perioden_mittel, 8)
            neu[p + "abtrieb"] = round(-k_cl.perioden_mittel, 8)
            neu[p + "widerstand"] = round(k_cd.perioden_mittel, 8)
            neu[p + "mittel"] = "ganze_perioden"
    d_res = _datei(ordner, "residuen.csv")
    if d_res is not None:
        dek = residuen_abfall(d_res)
        if dek is not None:
            neu["residuen_abfall_dekaden"] = round(dek, 3)
    return neu
