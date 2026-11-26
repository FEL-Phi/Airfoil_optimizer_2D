"""Mehrfachbewertung: die besten Kandidaten eines DD-Laufs bei anderen Hoehen und Winkeln.

Wunsch Marco (19.11.2026): Am Auto bewegt sich der Fluegel durch Nicken und
Einfedern. Deshalb werden die besten Kandidaten eines fertigen Laufs noch
einmal gerechnet, mit dem tiefsten Punkt auf anderen Hoehen ueber der
Strasse. Geometrie und Bauraumpruefung bleiben genau wie im Lauf - nur die
Lage aendert sich.

Seit 23.11.2026 (V5, Entscheidung Marco):
  - Hoehen 30, 35, 40, 45, 55, 65, 70 und 90 mm (Test B2; 65 mm, weil dort
    mit fixierter Transition das Maximum liegen koennte, Zhang/Toet/Zerihan
    2006, Abschn. 4.5: h/c 0,112)
  - --winkel kipp: je Fluegel nur 0, Lauf-Winkel und Bremswinkel - fuer
    den Bremsfall reicht das, etwa viermal schneller
  - Kipppunkt (Gipfel der Kurve, Vorschlag Bodenabstand) nur mit
    --kipppunkt; seit 23.11. 16:29 standardmaessig AUS (Marco: "lass das
    bitte erstmal raus mit dem Kipppunkt, da muss ich nochmal eine Nacht
    drueber schlafen")
  - feiner Winkel-Sweep -8 ... +2 Grad in 1-Grad-Schritten (Test B1)
  - je Winkel bleibt der tiefste Punkt auf der jeweiligen Hoehe
    (--hoehe-je-winkel tiefster_punkt, wie die Laeufe seit 23.11.)
  - Bremsfall: 5 mm tiefer und 1 Grad mehr Anstellung (Nase runter) als im
    Lauf - aus der Matrix Hoehe x Winkel abgelesen
  - --parallel N: N Rechnungen gleichzeitig (HPC)
  - Kurven je Fluegel als Bild: c_L ueber der Hoehe und ueber dem Winkel

    python tools/dd_hoehen.py --aufbau <projekt>/aufbau.json \\
           --lauf <projekt>/<datum>_Optimization [--anzahl 4] [--parallel 6]
    python tools/dd_hoehen.py ... --kandidaten G005_CHILD_0005,G004_CHILD_0007
    python tools/dd_hoehen.py ... --hoehen 30,50 --winkel lauf     (wie bis 22.11.)

Ergebnis in <lauf>/04_Hoehenvergleich/:
    <Kandidat>_tief030mm/     ein Variantenordner je Kandidat und Hoehe
    Hoehenvergleich.csv/.txt  je Kandidat und Hoehe der gewaehlte Punkt
    Hoehen_Winkel_Matrix.csv  jeder Winkel jeder Hoehe (c_L, c_D, Klasse)
    Bremsfall.csv/.txt        normal (Lauf) gegen Bremsen, in Prozent
    Kipppunkt.csv/.txt        nur mit --kipppunkt (zurzeit aus): je Fluegel
                              Gipfel der Kurve Abtrieb ueber Hoehe, Abfall
                              darunter, Vorschlag Bodenabstand
    Kurve_<Kandidat>.png      c_L ueber Hoehe (beim Lauf-Winkel und beim
                              Bremsen, Gipfel und Vorschlag markiert) und c_L
                              ueber dem Winkel je Hoehe

Woher der Gipfel kommt: Messungen in Southampton am Tyrrell-Fluegel ueber
einem Rollband - Zhang & Zerihan, AIAA Journal 41(6), 2003, S. 1009-1010,
Abb. 5a: Maximum bei h/c = 0,079 (c = 380 mm Gesamtsehne, h = tiefster
Punkt); darunter "sharp reduction ... because of the boundary layer
separating". Fuer UNSERE Fluegel ist der Gipfel nicht gemessen - genau das
macht diese Mehrfachbewertung.

Bricht der Lauf ab, einfach neu starten: fertige Ordner (Flag vorhanden)
werden uebersprungen.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Lock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import werkstatt  # noqa: E402

ORDNER = "04_Hoehenvergleich"
FLAG = "Simulation_Completed.flag"
_NICHT_GENE = {"candidate_id", "source", "generation"}

# seit 23.11. nachmittags gleichmaessig 5 mm von 30 bis 70 (Gipfel genauer), dazu 90
HOEHEN_STANDARD = "30,35,40,45,55,65,70,90"
WINKEL_STANDARD = "-8,-7,-6,-5,-4,-3,-2,-1,0,1,2"
# Bremsfall (V5): so viel tiefer und so viel mehr Anstellung als im Lauf.
# Chalmers misst bei etwa 1 Grad Nicken -43 % Abtrieb am Frontfluegel
# (Kap. 7 [53]); die Front sinkt bei schneller Fahrt um etwa 11 mm ([50]).
BREMSEN_TIEFER_MM = 5.0
BREMSEN_WINKEL_GRAD = 1.0
# Vorschlag Bodenabstand: auf dieses Raster aufrunden (mm)
RASTER_MM = 5.0

_ausgabe = Lock()


def _zahl(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def bewertungen_lesen(lauf: Path) -> tuple[list[str], list[dict]]:
    """evaluations.csv eines Laufs (Phis Framework, ';'-getrennt) lesen."""
    datei = next(iter(sorted(Path(lauf).glob("**/evaluations.csv"))), None)
    if datei is None:
        raise FileNotFoundError(f"keine evaluations.csv unter {lauf}")
    with datei.open(encoding="utf-8-sig", newline="") as f:
        zeilen = list(csv.DictReader(f, delimiter=";"))
    if not zeilen:
        raise ValueError(f"{datei} ist leer")
    spalten = list(zeilen[0].keys())
    ende = spalten.index("C_D") if "C_D" in spalten else len(spalten)
    gene = [s for s in spalten[:ende] if s and s not in _NICHT_GENE]
    return gene, zeilen


def beste_waehlen(zeilen: list[dict], anzahl: int) -> list[dict]:
    """Die besten gerechneten Kandidaten.

    Reihenfolge wie bei Phis Framework: zulaessige zuerst, darunter der
    kleinste Widerstand; danach die mit dem kleinsten Constraint-Verstoss
    (so gibt es auch dann eine Auswahl, wenn noch keiner c_L 3 schafft, wie
    in Lauf v2). Nicht gebaute Kandidaten (Baubar verletzt) zaehlen nicht.
    Doppelte Erbgute (Elite in spaeteren Generationen) nur einmal.

    Pareto-Lauf (V3, Spalte constraint_Nutzbar_*): ueber die Pareto-Reihe
    verteilt, vom meisten Abtrieb bis zum wenigsten Widerstand.
    """
    if zeilen and any(k.startswith("constraint_Nutzbar") for k in zeilen[0]):
        from fse_aero import stufe2
        return stufe2.pareto_verteilt(zeilen, anzahl)
    kandidaten, gesehen = [], set()
    for z in zeilen:
        if str(z.get("status", "")).lower() != "completed":
            continue
        cd = _zahl(z.get("C_D"))
        if cd is None:
            continue
        baubar = _zahl(z.get("constraint_Baubar_violation")) or 0.0
        if baubar > 0.0:
            continue
        zulaessig = str(z.get("feasible", "")).strip().lower() == "true"
        verstoss = _zahl(z.get("total_constraint_violation")) or 0.0
        kandidaten.append((0 if zulaessig else 1, 0.0 if zulaessig else verstoss, cd, z))
    kandidaten.sort(key=lambda k: k[:3])
    beste = []
    for *_, z in kandidaten:
        schluessel = tuple(round(_zahl(v) or 0.0, 9) for k, v in z.items()
                           if k not in _NICHT_GENE and k not in ("C_D",) and _zahl(v) is not None
                           and not k.startswith("constraint_") and k != "total_constraint_violation")
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        beste.append(z)
        if len(beste) >= anzahl:
            break
    return beste


def bestimmte_waehlen(zeilen: list[dict], kennungen: list[str]) -> list[dict]:
    """Kandidaten nach Namen (Teil der candidate_id, z. B. G005_CHILD_0005)."""
    gewaehlt = []
    for k in kennungen:
        treffer = [z for z in zeilen if k.strip() and k.strip() in z.get("candidate_id", "")]
        if not treffer:
            raise ValueError(f"Kandidat {k} nicht in evaluations.csv")
        gewaehlt.append(treffer[0])
    return gewaehlt


def parameter_schreiben(datei: Path, gene: list[str], zeile: dict) -> None:
    text = "".join(f"{g}={float(zeile[g]):.12g}\n" for g in gene)
    datei.write_text(text, encoding="utf-8", newline="\n")


def _post_lesen(ordner: Path) -> dict:
    datei = ordner / werkstatt.POSTPROCESSING
    if not datei.exists():
        return {}
    return werkstatt.parameter_lesen(datei)


def _sweep_lesen(ordner: Path) -> list[dict]:
    """sweep.csv eines Ordners (oben oder in Daten/)."""
    for d in (ordner / "sweep.csv", ordner / "Daten" / "sweep.csv"):
        if d.exists():
            with d.open(encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f, delimiter=";"))
    return []


def _ordnername(kennung: str, h: float) -> str:
    return f"{kennung}_tief{h:03.0f}mm"


def _lauf_winkel(z: dict, lauf: Path) -> float | None:
    """Der Winkel, bei dem der Kandidat im Lauf bewertet wurde."""
    w = _zahl(z.get("Winkel_grad"))
    if w is not None:
        return w
    for d in Path(lauf).glob(f"**/{z['candidate_id']}/Postprocessing.txt"):
        return werkstatt.parameter_lesen(d).get("Winkel_grad")
    return None


def _interpoliert(punkte: list[tuple[float, float, float]], winkel: float):
    """c_L und c_D bei 'winkel' aus (Winkel, c_L, c_D) - geradlinig zwischen
    den beiden Nachbarn. None ausserhalb des gerechneten Bereichs."""
    punkte = sorted(punkte)
    for (w1, l1, d1), (w2, l2, d2) in zip(punkte, punkte[1:]):
        if w1 - 1e-9 <= winkel <= w2 + 1e-9:
            t = 0.0 if w2 == w1 else (winkel - w1) / (w2 - w1)
            return l1 + t * (l2 - l1), d1 + t * (d2 - d1)
    for w, l, d in punkte:
        if abs(w - winkel) < 1e-9:
            return l, d
    return None


def _wert(eigene: list[dict], hoehe: float, winkel: float):
    """c_L und c_D bei (Hoehe, Winkel) aus der Matrix eines Kandidaten:
    je Hoehe im Winkel interpoliert, dann geradlinig zwischen den beiden
    benachbarten gerechneten Hoehen. None ausserhalb."""
    hoehen = sorted({float(r["tiefster_Punkt_mm"]) for r in eigene})

    def bei(h):
        p = [(float(r["Winkel_grad"]), float(r["C_L"]), float(r["C_D"])) for r in eigene
             if abs(float(r["tiefster_Punkt_mm"]) - h) < 1e-6]
        return _interpoliert(p, winkel)

    for h in hoehen:
        if abs(h - hoehe) < 1e-6:
            return bei(h)
    for h1, h2 in zip(hoehen, hoehen[1:]):
        if h1 < hoehe < h2:
            a, b = bei(h1), bei(h2)
            if a is None or b is None:
                return None
            t = (hoehe - h1) / (h2 - h1)
            return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
    return None


def _gipfel(punkte: list[tuple[float, float]]) -> tuple[float, float, str]:
    """(Hoehe, c_L, Lage) des groessten c_L ueber der Hoehe. Liegt das
    Maximum innen, Parabel durch den Hoechstwert und seine Nachbarn.
    Lage: "innen", "unten" (Gipfel bei oder unter der tiefsten gerechneten
    Hoehe - im ganzen Bereich noch auf der flachen Seite) oder "oben"."""
    punkte = sorted(punkte)
    i = max(range(len(punkte)), key=lambda k: punkte[k][1])
    h, c = punkte[i]
    if i == 0:
        return h, c, "unten"
    if i == len(punkte) - 1:
        return h, c, "oben"
    (h0, c0), (h2, c2) = punkte[i - 1], punkte[i + 1]
    # Parabel durch drei Punkte (ungleiche Abstaende)
    nenner = (h0 - h) * (h0 - h2) * (h - h2)
    if abs(nenner) > 1e-12:
        a = (h2 * (c - c0) + h * (c0 - c2) + h0 * (c2 - c)) / nenner
        b = (h2 * h2 * (c0 - c) + h * h * (c2 - c0) + h0 * h0 * (c - c2)) / nenner
        if a < 0:
            hs = -b / (2 * a)
            if h0 <= hs <= h2:
                cs = c + a * (hs - h) ** 2 + (2 * a * h + b) * (hs - h)
                return hs, max(cs, c), "innen"
    return h, c, "innen"


def kipppunkt(laufwerte: list[dict], mat: list[dict], basis_mm: float, lauf: Path) -> list[dict]:
    """Je Kandidat: Gipfel der Kurve Abtrieb ueber Hoehe (beim Winkel aus dem
    Lauf und beim Bremswinkel), Abfall darunter und Vorschlag fuer den
    Bodenabstand: so hoch, dass der Fluegel auch beim Bremsen (5 mm tiefer,
    1 Grad steiler) noch auf oder ueber dem Gipfel des Bremswinkels sitzt -
    auf 5 mm aufgerundet, nie unter 30 mm (T 2.2.1)."""
    zeilen = []
    for z in laufwerte:
        eigene = [r for r in mat if r["Kandidat"] == z["candidate_id"]]
        w0 = _lauf_winkel(z, lauf)
        if not eigene or w0 is None:
            continue
        hoehen = sorted({float(r["tiefster_Punkt_mm"]) for r in eigene})

        def kurve(w):
            pkt = []
            for h in hoehen:
                v = _wert(eigene, h, w)
                if v is not None:
                    pkt.append((h, v[0]))
            return pkt

        k_lauf, k_brems = kurve(w0), kurve(w0 + BREMSEN_WINKEL_GRAD)
        zeile = {"Kandidat": z["candidate_id"], "Winkel_Lauf_grad": f"{w0:+.2f}",
                 "Gipfel_mm": "", "Gipfel_C_L": "", "Gipfel_Bremswinkel_mm": "",
                 "Abfall_10mm_unter_Gipfel_Prozent": "", "C_L_bei_Lauf_mm": "",
                 "Vorschlag_Bodenabstand_mm": "", "C_L_beim_Vorschlag": "",
                 "Aenderung_zum_Lauf_Prozent": "", "Bremsen_beim_Vorschlag_Prozent": "",
                 "Hinweis": ""}
        if len(k_lauf) < 3:
            zeile["Hinweis"] = "zu wenige Hoehen gerechnet"
            zeilen.append(zeile)
            continue
        hg, cg, lage = _gipfel(k_lauf)
        zeile["Gipfel_mm"], zeile["Gipfel_C_L"] = f"{hg:.1f}", f"{cg:.4f}"
        unter = _wert(eigene, hg - 10.0, w0)
        if unter is not None and abs(cg) > 1e-9:
            zeile["Abfall_10mm_unter_Gipfel_Prozent"] = f"{100.0 * (unter[0] / cg - 1.0):+.1f}"
        hb = hg
        if len(k_brems) >= 3:
            hb, _, lage_b = _gipfel(k_brems)
            zeile["Gipfel_Bremswinkel_mm"] = f"{hb:.1f}"
        else:
            lage_b = lage
        if lage == "unten" and lage_b == "unten":
            vorschlag = max(30.0, basis_mm)
            zeile["Hinweis"] = (f"Gipfel bei oder unter {hoehen[0]:g} mm - im ganzen Bereich "
                                "flache Seite; Lauf-Hoehe kann bleiben")
        else:
            bedarf = max(hg, hb) + BREMSEN_TIEFER_MM
            vorschlag = max(30.0, RASTER_MM * -(-bedarf // RASTER_MM))
            if lage == "oben" or lage_b == "oben":
                zeile["Hinweis"] = (f"Gipfel bei oder ueber {hoehen[-1]:g} mm - hoehere Hoehen "
                                    "rechnen")
        zeile["Vorschlag_Bodenabstand_mm"] = f"{vorschlag:g}"
        lauf_wert = _wert(eigene, basis_mm, w0)
        vor_wert = _wert(eigene, vorschlag, w0)
        brems_wert = _wert(eigene, vorschlag - BREMSEN_TIEFER_MM, w0 + BREMSEN_WINKEL_GRAD)
        if lauf_wert:
            zeile["C_L_bei_Lauf_mm"] = f"{lauf_wert[0]:.4f}"
        if vor_wert:
            zeile["C_L_beim_Vorschlag"] = f"{vor_wert[0]:.4f}"
            if lauf_wert and abs(lauf_wert[0]) > 1e-9:
                zeile["Aenderung_zum_Lauf_Prozent"] = f"{100.0 * (vor_wert[0] / lauf_wert[0] - 1.0):+.1f}"
            if brems_wert and abs(vor_wert[0]) > 1e-9:
                zeile["Bremsen_beim_Vorschlag_Prozent"] = f"{100.0 * (brems_wert[0] / vor_wert[0] - 1.0):+.1f}"
        zeilen.append(zeile)
    return zeilen


def matrix(ziel: Path, laufwerte: list[dict], hoehen: list[float]) -> list[dict]:
    """Alle Winkel aller Hoehen aller Kandidaten (aus sweep.csv)."""
    zeilen = []
    for z in laufwerte:
        for h in hoehen:
            for k in _sweep_lesen(ziel / _ordnername(z["candidate_id"], h)):
                if str(k.get("status", "")).lower() != "ok":
                    continue
                zeilen.append({"Kandidat": z["candidate_id"], "tiefster_Punkt_mm": f"{h:g}",
                               "Winkel_grad": f"{float(k['winkel_grad']):+g}",
                               "C_L": f"{float(k['abtrieb']):.5f}",
                               "C_D": f"{float(k['widerstand']):.5f}",
                               "Klasse": k.get("unruhe") or ("ruhig" if str(k.get("stationaer", "")).lower() == "ja" else "unruhig")})
    return zeilen


def bremsfall(laufwerte: list[dict], mat: list[dict], basis_mm: float, lauf: Path) -> list[dict]:
    """Normal (Lauf-Hoehe, Lauf-Winkel) gegen Bremsen (tiefer, steiler)."""
    zeilen = []
    for z in laufwerte:
        w0 = _lauf_winkel(z, lauf)
        if w0 is None:
            continue
        eigene = [r for r in mat if r["Kandidat"] == z["candidate_id"]]
        # seit 23.11. nachmittags auch zwischen zwei gerechneten Hoehen (Lauf-Hoehe frei)
        normal = _wert(eigene, basis_mm, w0)
        brems = _wert(eigene, basis_mm - BREMSEN_TIEFER_MM, w0 + BREMSEN_WINKEL_GRAD)
        zeile = {"Kandidat": z["candidate_id"], "Winkel_Lauf_grad": f"{w0:+.2f}",
                 "C_L_normal": "", "C_L_bremsen": "", "Aenderung_C_L_Prozent": "",
                 "C_D_normal": "", "C_D_bremsen": ""}
        if normal:
            zeile["C_L_normal"], zeile["C_D_normal"] = f"{normal[0]:.4f}", f"{normal[1]:.4f}"
        if brems:
            zeile["C_L_bremsen"], zeile["C_D_bremsen"] = f"{brems[0]:.4f}", f"{brems[1]:.4f}"
        if normal and brems and abs(normal[0]) > 1e-9:
            zeile["Aenderung_C_L_Prozent"] = f"{100.0 * (brems[0] / normal[0] - 1.0):+.1f}"
        zeilen.append(zeile)
    return zeilen


def _csv_schreiben(datei: Path, zeilen: list[dict], spalten: list[str]) -> None:
    with datei.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=spalten, delimiter=";")
        w.writeheader()
        w.writerows(zeilen)


def _text(zeilen: list[dict], spalten: list[str], kopf: list[str]) -> str:
    breite = [max(len(s), *(len(str(r.get(s, ""))) for r in zeilen)) if zeilen else len(s)
              for s in spalten]
    text = list(kopf)
    text.append("  ".join(s.ljust(b) for s, b in zip(spalten, breite)))
    text.append("  ".join("-" * b for b in breite))
    for r in zeilen:
        text.append("  ".join(str(r.get(s, "")).ljust(b) for s, b in zip(spalten, breite)))
    return "\n".join(text) + "\n"


def kurven_zeichnen(ziel: Path, laufwerte: list[dict], mat: list[dict], basis_mm: float,
                    lauf: Path, kipp: list[dict] | None = None) -> list[Path]:
    """Je Kandidat ein Bild: c_L ueber der Hoehe und c_L ueber dem Winkel."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    bilder = []
    for z in laufwerte:
        eigene = [r for r in mat if r["Kandidat"] == z["candidate_id"]]
        if not eigene:
            continue
        w0 = _lauf_winkel(z, lauf)
        hoehen = sorted({float(r["tiefster_Punkt_mm"]) for r in eigene})
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
        for winkel, name, stil in ((w0, "Winkel aus dem Lauf", "-o"),
                                   (None if w0 is None else w0 + BREMSEN_WINKEL_GRAD,
                                    f"+{BREMSEN_WINKEL_GRAD:g} Grad (Bremsen)", "--s")):
            if winkel is None:
                continue
            xs, ys = [], []
            for h in hoehen:
                p = [(float(r["Winkel_grad"]), float(r["C_L"]), float(r["C_D"])) for r in eigene
                     if abs(float(r["tiefster_Punkt_mm"]) - h) < 1e-6]
                wert = _interpoliert(p, winkel)
                if wert:
                    xs.append(h)
                    ys.append(wert[0])
            if xs:
                a1.plot(xs, ys, stil, label=f"{name} ({winkel:+.1f} Grad)")
        a1.axvline(basis_mm, color="0.6", lw=0.8, ls=":", label=f"Lauf {basis_mm:g} mm")
        k = next((r for r in (kipp or []) if r["Kandidat"] == z["candidate_id"]), None)
        if k and k.get("Gipfel_mm"):
            a1.axvline(float(k["Gipfel_mm"]), color="tab:red", lw=0.8, ls="--",
                       label=f"Gipfel {float(k['Gipfel_mm']):.0f} mm")
        if k and k.get("Vorschlag_Bodenabstand_mm"):
            a1.axvline(float(k["Vorschlag_Bodenabstand_mm"]), color="tab:green", lw=1.2,
                       label=f"Vorschlag {k['Vorschlag_Bodenabstand_mm']} mm")
        a1.set_xlabel("tiefster Punkt ueber der Strasse [mm]")
        a1.set_ylabel("c_L (bezogen auf 1 m^2)")
        a1.set_title("Abtrieb ueber der Hoehe")
        a1.legend(fontsize=8)
        a1.grid(alpha=0.3)
        for h in hoehen:
            p = sorted((float(r["Winkel_grad"]), float(r["C_L"])) for r in eigene
                       if abs(float(r["tiefster_Punkt_mm"]) - h) < 1e-6)
            if p:
                a2.plot([q[0] for q in p], [q[1] for q in p], "-o", ms=3, label=f"{h:g} mm")
        a2.set_xlabel("Winkel [Grad]  (+ = mehr Anstellung)")
        a2.set_ylabel("c_L (bezogen auf 1 m^2)")
        a2.set_title("Abtrieb ueber dem Winkel je Hoehe")
        a2.legend(fontsize=7, ncol=2)
        a2.grid(alpha=0.3)
        fig.suptitle(z["candidate_id"])
        fig.tight_layout()
        datei = ziel / f"Kurve_{z['candidate_id']}.png"
        fig.savefig(datei, dpi=150)
        plt.close(fig)
        bilder.append(datei)
    return bilder


def basis_hinweis(aufbau_pfad: Path) -> str:
    """Zeile fuer die Kopfzeilen: mit welcher Basis-Sim der Lauf rechnete und
    mit welcher jetzt nachgerechnet wird (Lauf v5 z. B. mit v1, seit 23.11. v4.2)."""
    try:
        e = json.loads((Path(aufbau_pfad).parent / "lauf_einstellungen.json").read_text(encoding="utf-8"))
        lauf_sim = str(e.get("sim") or "").replace("\\", "/").split("/")[-1]
    except (OSError, ValueError):
        lauf_sim = ""
    import os
    jetzt = os.environ.get("FSE_SIM_NAME", "").strip().replace("\\", "/").split("/")[-1]
    try:
        if jetzt:
            raise StopIteration
        a = json.loads(Path(aufbau_pfad).read_text(encoding="utf-8"))
        import yaml
        q = Path(a.get("fse_config") or WURZEL / "config" / "default.yaml")
        d = yaml.safe_load(q.read_text(encoding="utf-8")) or {}
        jetzt = str((d.get("starccm") or {}).get("simdatei") or "").replace("\\", "/").split("/")[-1]
    except StopIteration:
        pass
    except Exception:                    # noqa: BLE001 - nur ein Hinweis
        jetzt = ""
    if lauf_sim and jetzt and lauf_sim != jetzt:
        return (f"Achtung: Der Lauf rechnete mit {lauf_sim}, die Nachrechnung mit {jetzt}. "
                "Lauf-Werte und Nachrechnung sind deshalb nicht direkt vergleichbar; Kipppunkt "
                "und Bremsfall stammen nur aus der Nachrechnung.")
    return f"Basis-Sim: {jetzt or lauf_sim or 'unbekannt'}."


def zusammenfassen(ziel: Path, laufwerte: list[dict], hoehen: list[float],
                   basis_mm: float, lauf: Path | None = None, hinweis: str = "",
                   mit_kipppunkt: bool = False) -> Path:
    zeilen = []
    for z in laufwerte:
        kennung = z["candidate_id"]
        cl_lauf = _zahl(z.get("constraint_Abtrieb_value"))
        if cl_lauf is None:                       # Pareto-Lauf: C_L ist ein Ziel
            cl_lauf = _zahl(z.get("C_L"))
        zeilen.append({"Kandidat": kennung, "tiefster_Punkt_mm": f"{basis_mm:g}",
                       "Quelle": "Lauf", "C_L": "" if cl_lauf is None else f"{-cl_lauf:.5f}",
                       "C_D": f"{float(z['C_D']):.5f}", "Winkel_grad": "", "Status": "ok"})
        for h in hoehen:
            ordner = ziel / _ordnername(kennung, h)
            post = _post_lesen(ordner)
            fehler = (ordner / werkstatt.FEHLERDATEI)
            if post and post.get("Geometrie", 0.0) == 0.0 and (ordner / FLAG).exists():
                status = "ok"
            elif fehler.exists():
                status = "Fehler: " + fehler.read_text(encoding="utf-8").strip().splitlines()[0][:120]
            else:
                status = "offen"
            zeilen.append({"Kandidat": kennung, "tiefster_Punkt_mm": f"{h:g}", "Quelle": "Nachrechnung",
                           "C_L": f"{-post['C_L']:.5f}" if "C_L" in post and status == "ok" else "",
                           "C_D": f"{post['C_D']:.5f}" if "C_D" in post and status == "ok" else "",
                           "Winkel_grad": f"{post['Winkel_grad']:+.2f}" if "Winkel_grad" in post else "",
                           "Status": status})
    zeilen.sort(key=lambda r: (r["Kandidat"], float(r["tiefster_Punkt_mm"])))
    spalten = ["Kandidat", "tiefster_Punkt_mm", "Quelle", "C_L", "C_D", "Winkel_grad", "Status"]
    csv_datei = ziel / "Hoehenvergleich.csv"
    _csv_schreiben(csv_datei, zeilen, spalten)
    (ziel / "Hoehenvergleich.txt").write_text(_text(zeilen, spalten, [
        "Hoehenvergleich der besten Kandidaten "
        f"(Stand {datetime.now():%d.%m.%Y %H:%M})",
        "C_L = Abtrieb positiv, bezogen auf A_ref = 1 m^2 (wie im Lauf).",
        f"Im Lauf sass der tiefste Punkt auf {basis_mm:g} mm.", hinweis, ""]), encoding="utf-8")

    # V5: Matrix, Bremsfall, Kurven
    mat = matrix(ziel, laufwerte, hoehen)
    m_spalten = ["Kandidat", "tiefster_Punkt_mm", "Winkel_grad", "C_L", "C_D", "Klasse"]
    _csv_schreiben(ziel / "Hoehen_Winkel_Matrix.csv", mat, m_spalten)
    kipp = None
    if lauf is not None:
        br = bremsfall(laufwerte, mat, basis_mm, lauf)
        b_spalten = ["Kandidat", "Winkel_Lauf_grad", "C_L_normal", "C_L_bremsen",
                     "Aenderung_C_L_Prozent", "C_D_normal", "C_D_bremsen"]
        _csv_schreiben(ziel / "Bremsfall.csv", br, b_spalten)
        (ziel / "Bremsfall.txt").write_text(_text(br, b_spalten, [
            f"Bremsfall: {BREMSEN_TIEFER_MM:g} mm tiefer und {BREMSEN_WINKEL_GRAD:+g} Grad "
            f"gegenueber dem Lauf ({basis_mm:g} mm, Winkel aus dem Lauf).",
            "Zwischen zwei gerechneten Winkeln geradlinig interpoliert. Leer = Hoehe oder "
            "Winkel nicht gerechnet.", ""]), encoding="utf-8")
        kipp = kipppunkt(laufwerte, mat, basis_mm, lauf) if mit_kipppunkt else None
    if lauf is not None and kipp is not None:
        k_spalten = ["Kandidat", "Winkel_Lauf_grad", "Gipfel_mm", "Gipfel_C_L",
                     "Gipfel_Bremswinkel_mm", "Abfall_10mm_unter_Gipfel_Prozent",
                     "C_L_bei_Lauf_mm", "Vorschlag_Bodenabstand_mm", "C_L_beim_Vorschlag",
                     "Aenderung_zum_Lauf_Prozent", "Bremsen_beim_Vorschlag_Prozent", "Hinweis"]
        _csv_schreiben(ziel / "Kipppunkt.csv", kipp, k_spalten)
        vorschlaege = [float(r["Vorschlag_Bodenabstand_mm"]) for r in kipp
                       if r.get("Vorschlag_Bodenabstand_mm")]
        gesamt = (f"Vorschlag fuer den naechsten Lauf: {max(vorschlaege):g} mm (der hoechste der "
                  f"Fluegel oben, damit keiner beim Bremsen auf die steile Seite rutscht)."
                  if vorschlaege else "Noch kein Vorschlag (zu wenige Hoehen gerechnet).")
        (ziel / "Kipppunkt.txt").write_text(_text(kipp, k_spalten, [
            f"Kipppunkt (Stand {datetime.now():%d.%m.%Y %H:%M}): Gipfel der Kurve Abtrieb ueber "
            "Hoehe beim Winkel aus dem Lauf.",
            f"Vorschlag Bodenabstand = Gipfel (auch beim Bremswinkel {BREMSEN_WINKEL_GRAD:+g} Grad) "
            f"+ {BREMSEN_TIEFER_MM:g} mm Bremsweg, auf {RASTER_MM:g} mm aufgerundet, mindestens 30 mm "
            "(T 2.2.1).",
            f"Lauf-Hoehe: {basis_mm:g} mm. Gipfel zwischen gerechneten Hoehen per Parabel geschaetzt "
            "(eher etwas zu hoch als zu tief).", hinweis,
            "Literatur zum Gipfel: Zhang & Zerihan, AIAA J. 41(6) 2003, S. 1009-1010, Abb. 5a "
            "(Maximum bei h/c = 0,079, darunter steiler Abfall durch Abloesung).",
            gesamt, ""]), encoding="utf-8")
    if lauf is not None:
        kurven_zeichnen(ziel, laufwerte, mat, basis_mm, lauf, kipp)
    return csv_datei


def main(argv: list[str] | None = None) -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("--aufbau", required=True, help="aufbau.json des Projekts")
    z.add_argument("--lauf", required=True, help="Ordner des fertigen Laufs (..._Optimization)")
    z.add_argument("--hoehen", default=HOEHEN_STANDARD,
                   help=f"tiefster Punkt in mm, kommagetrennt (Standard {HOEHEN_STANDARD})")
    z.add_argument("--winkel", default=WINKEL_STANDARD,
                   help=f"Winkelreihe, kommagetrennt (Standard {WINKEL_STANDARD}); "
                        "'lauf' = dieselbe wie im Lauf; 'kipp' = je Fluegel nur 0, der "
                        "Winkel aus dem Lauf und der Bremswinkel (+1 Grad) - reicht fuer "
                        "den Bremsfall, etwa viermal schneller")
    z.add_argument("--kipppunkt", action="store_true",
                   help="zusaetzlich Kipppunkt.csv/.txt und Gipfel-Linien im Kurvenbild "
                        "(zurzeit standardmaessig aus, Marco 23.11.2026)")
    z.add_argument("--hoehe-je-winkel", choices=("tiefster_punkt", "nase"),
                   default="tiefster_punkt", dest="sweep_hoehe")
    z.add_argument("--anzahl", type=int, default=4, help="wie viele beste Kandidaten (Standard 4)")
    z.add_argument("--kandidaten", default="",
                   help="statt der besten: diese Kandidaten (Teil der candidate_id, kommagetrennt)")
    z.add_argument("--parallel", type=int, default=1,
                   help="so viele Rechnungen gleichzeitig (HPC: Lizenzplaetze; Standard 1)")
    z.add_argument("--bewertung", choices=werkstatt.BEWERTUNGEN, default=None,
                   help="ueberschreibt die Bewertung aus aufbau.json (panel = schneller Test)")
    a = z.parse_args(argv)

    aufbau = Path(a.aufbau)
    lauf = Path(a.lauf)
    hoehen = [float(h) for h in a.hoehen.replace(";", ",").split(",") if h.strip()]
    modus = a.winkel.strip().lower()
    winkel = None if modus in ("lauf", "kipp") else \
        [float(w) for w in a.winkel.replace(";", ",").split(",") if w.strip()]
    if winkel is not None and 0.0 not in winkel:
        z.error("Die Winkelreihe muss 0 enthalten (Master-Kette der Basis-Sim).")
    basis_mm = float(json.loads(aufbau.read_text(encoding="utf-8"))["konfiguration"]
                     .get("bodenabstand_mm", 45.0))
    gene, zeilen = bewertungen_lesen(lauf)
    beste = (bestimmte_waehlen(zeilen, a.kandidaten.split(",")) if a.kandidaten.strip()
             else beste_waehlen(zeilen, a.anzahl))
    if not beste:
        print("Kein gerechneter, baubarer Kandidat in evaluations.csv - nichts zu tun.")
        return 1
    ziel = lauf / ORDNER
    ziel.mkdir(exist_ok=True)
    print(f"Mehrfachbewertung: {len(beste)} Kandidaten x {len(hoehen)} Hoehen "
          f"({', '.join(f'{h:g}' for h in hoehen)} mm; im Lauf {basis_mm:g} mm), Winkel "
          + ("je Fluegel 0, Lauf-Winkel und Bremswinkel" if modus == "kipp" else
             "wie im Lauf" if winkel is None else " ".join(f"{w:+g}" for w in winkel))
          + f", {a.parallel} gleichzeitig")
    for z_ in beste:
        print(f"  {z_['candidate_id']}: C_D {float(z_['C_D']):.5f}, "
              f"zulaessig {z_.get('feasible')}")

    auftraege = [(z_, h) for z_ in beste for h in hoehen
                 if not (ziel / _ordnername(z_["candidate_id"], h) / FLAG).exists()]
    fertig = len(beste) * len(hoehen) - len(auftraege)
    if fertig:
        print(f"{fertig} Ordner schon fertig - uebersprungen")

    def rechnen(auftrag) -> bool:
        z_, h = auftrag
        ordner = ziel / _ordnername(z_["candidate_id"], h)
        ordner.mkdir(exist_ok=True)
        (ordner / werkstatt.FEHLERDATEI).unlink(missing_ok=True)
        parameter = ordner / "Parameter.txt"
        parameter_schreiben(parameter, gene, z_)
        log = ordner / "werkstatt.log"

        def melden(text: str) -> None:
            zeile = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
            with _ausgabe:
                print(zeile, flush=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(zeile + "\n")

        ok = True
        eigene_winkel = winkel
        if modus == "kipp":
            w0 = _lauf_winkel(z_, lauf)
            eigene_winkel = None if w0 is None else sorted(
                {0.0, round(w0, 3), round(w0 + BREMSEN_WINKEL_GRAD, 3)})
        try:
            werkstatt.kandidat_rechnen(aufbau, ordner, parameter, melden=melden,
                                       bewertung=a.bewertung, sim_bodenabstand_mm=h,
                                       sim_winkel=eigene_winkel, sim_hoehe=a.sweep_hoehe)
            werkstatt.fertig_melden(ordner / FLAG, ordner)
        except Exception as fehler:      # noqa: BLE001 - weiter mit dem naechsten
            ok = False
            melden(f"gescheitert: {type(fehler).__name__}: {fehler}")
            werkstatt.fehler_melden(ordner, f"{fehler}\n\n{traceback.format_exc()}")
        finally:
            try:
                werkstatt.aufraeumen(ordner)
            except Exception:            # noqa: BLE001
                pass
        return ok

    with ThreadPoolExecutor(max_workers=max(1, int(a.parallel))) as pool:
        ergebnisse = list(pool.map(rechnen, auftraege))
    fehlschlaege = sum(1 for e in ergebnisse if not e)

    datei = zusammenfassen(ziel, beste, hoehen, basis_mm, lauf, basis_hinweis(aufbau),
                           mit_kipppunkt=a.kipppunkt)
    print(f"\nFertig. Tabellen und Bilder in: {ziel}")
    print((ziel / "Hoehenvergleich.txt").read_text(encoding="utf-8"))
    if (ziel / "Bremsfall.txt").exists():
        print((ziel / "Bremsfall.txt").read_text(encoding="utf-8"))
    if a.kipppunkt and (ziel / "Kipppunkt.txt").exists():
        print((ziel / "Kipppunkt.txt").read_text(encoding="utf-8"))
    return 0 if fehlschlaege == 0 else 2 if datei else 2


if __name__ == "__main__":
    raise SystemExit(main())
