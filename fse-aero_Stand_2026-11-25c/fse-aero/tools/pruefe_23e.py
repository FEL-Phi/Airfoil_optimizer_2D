"""Pruefung Werkzeug 23e (Entscheidungen Marco 24.11.2026).

  V13  Literatur-Startentwuerfe: ein paar Plaetze der ersten Generation mit
       der Lage der Flaps aus dem Motorsport mit Bodeneffekt (Zhang & Zerihan
       2003, Granados-Ortiz 2023), Form und Sehnen zufaellig
  FR   Faustregel dC_D/dC_L <= 3 (de Wilde 2021) entlang der Pareto-Front -
       Rechnung, Bild und Bericht

Die Knotensuche ohne Slurm (ipv6-allnodes) prueft pruefe_hpc.py.
"""
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.figure import Figure  # noqa: E402

from fse_aero import dd_baubar, dd_lauf, statistik, wing  # noqa: E402

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


arbeit = Path(tempfile.mkdtemp(prefix="fse_23e_"))


def projekt(name, **kw):
    e = dd_lauf.Einstellungen(name=name, bewertung="panel", population=8, **kw)
    ordner = dd_lauf.anlegen(e, projekte=arbeit / "p")
    namen = [p["name"] for p in json.loads((ordner / "config.json").read_text(encoding="utf-8"))["parameters"]]
    return ordner, namen, dd_baubar.Baubarkeit(ordner / "aufbau.json", namen, startgeneration_lesen=False)


def lage(b, x):
    """(Laenge, [(Spalt, Overlap, rel. Winkel) je Flap]) eines Entwurfs."""
    g = b.genom(np.asarray(x, float))
    v, _gr, platziert = b.verstoss(g)
    el = b.erbgut.zu_elementen(g)
    laenge = float(np.ptp(np.vstack([p.contour for p in platziert])[:, 0]))
    flaps = [(wing.slot_gap(platziert[i - 1], platziert[i])[0], float(el[i].overlap_mm),
              float(el[i].angle_deg - el[i - 1].angle_deg)) for i in range(b.main + 1, len(el))]
    return v, laenge, flaps


def passt(b, x, vorlage, toleranz=0.04):
    v, laenge, flaps = lage(b, x)
    soll_sp, soll_ov = vorlage["spalt"] * laenge, vorlage["overlap"] * laenge
    ok = v == 0.0 and all(abs(sp - soll_sp) <= toleranz * soll_sp + 0.3
                          and abs(ov - soll_ov) <= toleranz * soll_ov + 0.3
                          and abs(w - vorlage["winkel"]) < 1e-6 for sp, ov, w in flaps)
    text = f"L {laenge:.0f} mm, soll Spalt {soll_sp:.1f}/Overlap {soll_ov:.1f}: " + ", ".join(
        f"{sp:.1f}/{ov:.1f}/{w:.1f}°" for sp, ov, w in flaps)
    return ok, text


# ----------------------------------------------------------------------
print("-- V13: Einstellung")
pruefe("Vorgabe fuer neue Laeufe: 2 Literatur-Startentwuerfe", dd_lauf.Einstellungen().literatur_starts == 2)
p0, namen0, b0 = projekt("L0")
k = json.loads((p0 / "aufbau.json").read_text(encoding="utf-8"))["konfiguration"]
pruefe("aufbau.json traegt literatur_starts = 2", k.get("literatur_starts") == 2)
pruefe("lauf_einstellungen.json wieder lesbar", dd_lauf.Einstellungen.laden(p0).literatur_starts == 2)
(arbeit / "alt").mkdir()
(arbeit / "alt" / dd_lauf.EINSTELLUNGEN).write_text(json.dumps({"name": "v5"}), encoding="utf-8")
pruefe("alte Projekte (vor 24.11.) werden ohne Literatur-Startentwuerfe angezeigt",
       dd_lauf.Einstellungen.laden(arbeit / "alt").literatur_starts == 0)
pruefe("Pruefung der Eingabe: 11 ist zu viel",
       any("Literatur" in t for t in dd_lauf.Einstellungen(literatur_starts=11).probleme()))
faelle = {(2, 8): 2, (2, 4): 1, (2, 2): 0, (0, 20): 0, (5, 20): 5, (8, 20): 5, (1, 3): 1}
pruefe("hoechstens ein Viertel der Population, mindestens einer, Platz fuer das Startdesign",
       all(dd_baubar.anzahl_literatur(g, n) == soll for (g, n), soll in faelle.items()),
       str({f"{g}/{n}": dd_baubar.anzahl_literatur(g, n) for g, n in faelle}))

print("\n-- V13: Literatur-Entwuerfe (3 Elemente)")
for k_, vorlage in enumerate(dd_baubar.LITERATUR_LAGEN):
    x, name = b0.literatur(k_, np.random.default_rng(11 + k_))
    ok, text = passt(b0, x, vorlage) if x is not None else (False, "keiner gefunden")
    pruefe(f"{name}: baubar, Spalt/Overlap auf die Laenge bezogen, Winkel {vorlage['winkel']:g}°",
           ok, text)

print("\n-- V13: mit Slat (Slat bleibt, wie er ist)")
p1, namen1, b1 = projekt("L1", elemente=4, slats=1)
for k_, vorlage in enumerate(dd_baubar.LITERATUR_LAGEN):
    x, name = b1.literatur(k_, np.random.default_rng(21 + k_))
    ok, text = passt(b1, x, vorlage) if x is not None else (False, "keiner gefunden")
    pruefe(f"{name} mit Slat", ok, text)

print("\n-- V13: Winkel absolut (wie bis 19.11.)")
p2, namen2, b2 = projekt("L2", winkel_relativ=False, winkel_absolut=(-10.0, 60.0))
x, name = b2.literatur(1, np.random.default_rng(31))
ok, text = passt(b2, x, dd_baubar.LITERATUR_LAGEN[1]) if x is not None else (False, "keiner gefunden")
pruefe("auch mit absoluten Winkeln steht jeder Flap 8° steiler als sein Vorgaenger", ok, text)

print("\n-- V13: erste Generation im Framework (ohne AeroTool)")
rng = np.random.default_rng(5)
vorschlag = rng.uniform(b0.f_unten, b0.f_oben, (8, len(namen0)))
start, info = b0.startpopulation(vorschlag, rng)
ok1, t1 = passt(b0, start[1], dd_baubar.LITERATUR_LAGEN[0])
ok2, t2 = passt(b0, start[2], dd_baubar.LITERATUR_LAGEN[1])
pruefe("Plaetze 2 und 3 sind die Literatur-Entwuerfe, alle 8 baubar",
       info["literatur"] == 2 and ok1 and ok2 and info["nicht_gefunden"] == 0
       and all(b0.pruefen(x) == 0.0 for x in start), f"{info}")
pruefe("Platz 1 wird weiterhin ersetzt, wenn er nicht baubar ist",
       info["startdesign_baubar"] is not None and b0.pruefen(start[0]) == 0.0, str(info["startdesign_baubar"]))
b_aus = dd_baubar.Baubarkeit(p0 / "aufbau.json", namen0, startgeneration_lesen=False)
b_aus.lk.literatur_starts = 0
_s, info0 = b_aus.startpopulation(vorschlag, np.random.default_rng(5))
pruefe("literatur_starts = 0: wie bis zum 24.11. (keine Literatur)", info0["literatur"] == 0, str(info0))

print("\n-- V13: Startgeneration im AeroTool")
sg = dd_lauf.Startgeneration(p0)
entwuerfe = sg.erzeugen()
herkunft = [e.herkunft for e in entwuerfe]
pruefe("Platz 1 Startentwurf, 2-3 Literatur (mit Namen), Rest Zufall",
       herkunft[0] == "Startentwurf" and herkunft[1].startswith("Literatur: Bodeneffekt")
       and herkunft[2].startswith("Literatur: F1") and set(herkunft[3:]) == {"Zufall"}, str(herkunft))
pruefe("'alle neu' (eintrag) laesst Literatur-Plaetze Literatur",
       sg.eintrag(1).herkunft.startswith("Literatur") and sg.eintrag(3).herkunft == "Zufall")
sg.speichern()
b_vor = dd_baubar.Baubarkeit(p0 / "aufbau.json", namen0)
_s, info_v = b_vor.startpopulation(vorschlag, np.random.default_rng(5))
pruefe("mit startgeneration.json: genau diese Entwuerfe, keine zusaetzlichen Literatur-Entwuerfe",
       info_v["vorgegeben"] == 8 and info_v["literatur"] == 0
       and np.allclose(_s[1], np.clip(entwuerfe[1].werte, b_vor.f_unten, b_vor.f_oben)), str(info_v))

# ----------------------------------------------------------------------
print("\n-- Faustregel dC_D/dC_L <= 3")
cl = np.array([1.0, 2.0, 3.0, 4.0, 2.5])
cd = np.array([0.10, 0.20, 0.50, 4.00, 0.60])          # letzte: von 2 und 3 geschlagen
m = statistik.pareto_maske(cl, cd)
fr = statistik.faustregel(cl, cd, m)
pruefe("Pareto-Front 1-2-3-4, Steigungen 0,1 / 0,3 / 3,5",
       fr["punkte"] == [0, 1, 2, 3] and np.allclose(fr["steigungen"], [0.1, 0.3, 3.5]), str(fr["steigungen"]))
pruefe("Grenze beim dritten Punkt, danach ueberschritten",
       fr["grenze_index"] == 2 and fr["ueberschritten"])
fr2 = statistik.faustregel(cl[:3], cd[:3], np.ones(3, bool))
pruefe("ohne teuren Schritt: Grenze am Ende, nicht ueberschritten",
       fr2["grenze_index"] == 2 and not fr2["ueberschritten"])
fr3 = statistik.faustregel(cl[:1], cd[:1], np.ones(1, bool))
pruefe("ein Punkt: keine Aussage", fr3["grenze_index"] is None)
fr4 = statistik.faustregel(np.array([1.0, 1.0]), np.array([0.1, 0.2]), np.ones(2, bool))
pruefe("gleiches c_L: Schritt gilt als unendlich teuer", math.isinf(fr4["steigungen"][0]))

zeilen = [{"kennung": f"G00-K{i:02d}", "generation": "0", "status": "ok", "cl_nutzbar": str(a),
           "cd": str(b), "nutzbarer_winkel": "ja", "zulaessig": "ja"} for i, (a, b) in enumerate(zip(cl, cd))]
d = statistik.Laufdaten(name="FR", ordner=arbeit, zeilen=zeilen, lauf={"lauf": "FR"})
kz = statistik.kennzahlen(d)
pruefe("Kennzahlen: Faustregel bis G00-K02, ueberschritten",
       kz.get("faustregel", {}).get("bis") == "G00-K02" and kz["faustregel"]["ueberschritten"],
       str(kz.get("faustregel", {}).get("bis")))
text = statistik.bericht([d], [kz], {})
pruefe("Bericht nennt die Faustregel und die Schritte",
       "Faustregel ΔC_D/ΔC_L ≤ 3" in text and "G00-K02→G00-K03: 3,50" in text)
fig = Figure()
statistik.bild_pareto(d, fig)
beschriftung = [t.get_text() for t in fig.axes[0].get_legend().get_texts()]
pruefe("Bild: teurer Schritt gestrichelt, letzter lohnender Punkt mit Ring (Legende)",
       any("ΔC_D/ΔC_L > 3" in t for t in beschriftung)
       and any("bis hier lohnt mehr Abtrieb" in t for t in beschriftung), str(beschriftung))

n_ok = sum(ergebnisse)
print(f"\n{n_ok}/{len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if n_ok == len(ergebnisse) else 1)
