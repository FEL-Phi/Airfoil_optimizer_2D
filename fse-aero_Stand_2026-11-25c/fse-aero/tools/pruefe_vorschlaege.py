"""Pruefung: die Vorschlaege V1, V2, V4, V5, V6 und V8 (Entscheidungen Marco 23.11.2026).

  V1  Mindestlaenge 560 mm: Startdesign, Startgeneration und Kinder werden
      gestreckt, zu kurze Entwuerfe sind nicht baubar
  V2  Winkel -6/-4/-2/0/+2, tiefster Punkt je Winkel auf 45 mm
  V4  Unruhe in Klassen (ruhig / periodisch / driftend) aus den Verlaeufen
  V6  Suchgrenzen: Flap-Winkel 5-25, Spalt 3-20 mm, Flap-Sehne <= 100 %
  V8  Gurney-Gen: Zusatzparameter, Leiste im STEP als EINE Flaeche, Abgleich
  dazu: c_l bezogen auf die Gesamtlaenge in ERGEBNIS.txt

V5 (Mehrfachbewertung) prueft pruefe_dd.py mit dem ganzen kleinen Lauf.
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import (abgleich, dd_baubar, dd_lauf, kern, schleife, unruhe,  # noqa: E402
                      werkstatt, wing, winkel)

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


arbeit = Path(tempfile.mkdtemp(prefix="fse_vorschlaege_"))

# ----------------------------------------------------------------------
print("-- V1/V2/V6: Voreinstellungen fuer neue Laeufe")
e = dd_lauf.Einstellungen(name="V", bewertung="panel")
pruefe("V2: Winkel -6/-4/-2/0/+2, tiefster Punkt je Winkel", e.winkel == [-6, -4, -2, 0, 2]
       and e.sweep_hoehe == "tiefster_punkt")
pruefe("V6: Flap 5-25 Grad, Spalt 3-20 mm, Flap-Sehne 100 %",
       e.flap_winkel == (5.0, 25.0) and e.spalt_mm == (3.0, 20.0) and e.flap_sehne_max_prozent == 100.0)
pruefe("V1: Mindestlaenge 560 mm, V4: Unruhe-Klassen an, V8: Gurney aus",
       e.min_laenge_mm == 560.0 and e.unruhe_klassen and not e.gurney)
proj = dd_lauf.anlegen(e, projekte=arbeit / "p")
aufbau = json.loads((proj / "aufbau.json").read_text(encoding="utf-8"))
k = aufbau["konfiguration"]
pruefe("aufbau.json traegt Mindestlaenge, Hoehe je Winkel, Unruhe-Klassen, Flap 100 %",
       k["bauraum_min_laenge_mm"] == 560.0 and k["sweep_hoehe"] == "tiefster_punkt"
       and k["unruhe_klassen"] is True and k["verhaeltnis_max_prozent"] == 100.0)
alt = dd_lauf.Einstellungen.laden(proj)
pruefe("lauf_einstellungen.json wieder lesbar (neue Felder)",
       alt.min_laenge_mm == 560.0 and alt.sweep_hoehe == "tiefster_punkt")
(arbeit / "alt").mkdir()
(arbeit / "alt" / dd_lauf.EINSTELLUNGEN).write_text(json.dumps({"name": "v5", "spalt_mm": [3, 15]}),
                                                   encoding="utf-8")
alt = dd_lauf.Einstellungen.laden(arbeit / "alt")
pruefe("alte Projekte (vor 23.11.) werden so angezeigt, wie sie gerechnet wurden",
       alt.sweep_hoehe == "nase" and alt.min_laenge_mm == 0.0
       and alt.flap_sehne_max_prozent == 110.0 and not alt.unruhe_klassen)

# ----------------------------------------------------------------------
print("\n-- V1: Mindestlaenge")
konfig = json.loads((proj / "config.json").read_text(encoding="utf-8"))
namen = [p["name"] for p in konfig["parameters"]]
b = dd_baubar.Baubarkeit(proj / "aufbau.json", namen, startgeneration_lesen=False)


def laenge(genom):
    _v, _g, platziert = b.verstoss(genom)
    return float(np.ptp(np.vstack([p.contour for p in platziert])[:, 0])) if platziert else 0.0


pruefe("Startdesign baubar und mindestens 560 mm lang", b.verstoss(b.start)[0] == 0.0
       and laenge(b.start) >= 560.0 - 1e-6, f"{laenge(b.start):.1f} mm")
kurz = b.start.copy()
i_sehne = b.i_haupt_sehne
kurz[i_sehne] *= 0.8
v, gruende, _ = b.verstoss(kurz)
pruefe("zu kurzer Entwurf ist nicht baubar ('nur ... mm lang')",
       v > 0 and any("nur" in g and "mindestens 560" in g for g in gruende), "; ".join(gruende))
x_rep, bericht = b.reparieren(b.zahlen(kurz), np.random.default_rng(3))
pruefe("Reparatur streckt ihn (alle Sehnen, Overlap, Spalt mit einem Faktor)",
       bericht.art == "repariert" and any("strecken" in t for t in bericht.schritte)
       and b.pruefen(x_rep) == 0.0, " | ".join(bericht.schritte))
rng = np.random.default_rng(7)
start, info = b.startpopulation(rng.uniform(b.f_unten, b.f_oben, (6, len(namen))), rng)
pruefe("Startgeneration: alle baubar und >= 560 mm",
       info["nicht_gefunden"] == 0 and all(laenge(b.genom(x)) >= 560 - 1e-6 for x in start),
       str(info))

# ----------------------------------------------------------------------
print("\n-- V2: tiefster Punkt je Winkel auf 45 mm")
ordner = arbeit / "kandidat_v2"
ordner.mkdir()
param = ordner / "Parameter.txt"
param.write_text("".join(f"{n}={v:.12g}\n" for n, v in zip(namen, b.zahlen(b.start))),
                 encoding="utf-8")
post = werkstatt.kandidat_rechnen(proj / "aufbau.json", ordner, param, melden=lambda t: None)
uebersicht = next(ordner.glob("gen_*_kandidat_*.txt")).read_text(encoding="utf-8")
zeile = next(z for z in uebersicht.splitlines() if z.startswith("sweep_tiefster_mm"))
tiefste = [float(t) for t in zeile.split("=")[1].split()]
pruefe("Uebersicht: fuenf Winkel, jeder mit dem tiefsten Punkt auf 45 mm",
       len(tiefste) == 5 and all(abs(t - 45.0) < 1e-6 for t in tiefste), zeile)
erg = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
pruefe("c_l bezogen auf die Gesamtlaenge steht in ERGEBNIS.txt (Abtrieb / Laenge in m)",
       isinstance(erg.get("gesamtlaenge_mm"), float) and isinstance(erg.get("abtrieb_sehne"), float)
       and abs(erg["abtrieb_sehne"] * erg["gesamtlaenge_mm"] / 1000.0
               - float(erg.get("sweep_abtrieb_nutzbar", erg.get("abtrieb")))) < 1e-3,
       f"{erg.get('gesamtlaenge_mm')} mm, c_l {erg.get('abtrieb_sehne')}")

# ----------------------------------------------------------------------
print("\n-- V4: Unruhe in Klassen")
it = np.arange(1.0, 4001.0)
r = np.random.default_rng(0)
cl_ruhig = -2.5 + r.normal(0, 0.001, len(it))
cd_ruhig = 0.2 + r.normal(0, 0.0001, len(it))
cl_per = -2.5 * (1 + 0.03 * np.sin(2 * np.pi * it / 300))
cd_per = 0.2 * (1 + 0.08 * np.sin(2 * np.pi * it / 300 + 1))
cd_drift = 0.2 * (1 + 0.0001 * (it - 3000)) * (1 + 0.08 * np.sin(2 * np.pi * it / 300))
K = unruhe.kennwerte
pruefe("ruhig erkannt", unruhe.klasse(K(it, cl_ruhig), K(it, cd_ruhig)) == "ruhig")
pruefe("periodisch erkannt (Periode 300, +-3 % / +-8 %)",
       unruhe.klasse(K(it, cl_per), K(it, cd_per)) == "periodisch")
pruefe("driftend erkannt (Mittel wandert)", unruhe.klasse(K(it, cl_per), K(it, cd_drift)) == "driftend")
pruefe("Mittel ueber ganze Schwingungen trifft den wahren Mittelwert auf 0,1 %",
       abs(K(it, cd_per).perioden_mittel / 0.2 - 1) < 1e-3, f"{K(it, cd_per).perioden_mittel:.5f}")
pruefe("Periode 700 im Fenster 2000 noch erkannt (V20: Schwingungen bis 700 Iterationen)",
       unruhe.klasse(K(it, cl_per), K(it, 0.2 * (1 + 0.08 * np.sin(2 * np.pi * it / 700)))) == "periodisch")

fall = arbeit / "kandidat_v4"
fall.mkdir()


def _schreibe(datei, werte):
    datei.write_text("Iteration,Wert\n" + "".join(f"{i:.0f},{v:.8f}\n" for i, v in zip(it, werte)),
                     encoding="utf-8")


# drei Winkel: -2 ruhig, 0 periodisch, +2 driftend (neue Basis: eigene Kette je Winkel)
for nr, (cl, cd) in enumerate([(cl_ruhig, cd_ruhig), (cl_per * 1.05, cd_per), (cl_per * 1.1, cd_drift)], 1):
    _schreibe(fall / f"verlauf_cl_AOA_{nr:02d}.csv", cl)
    _schreibe(fall / f"verlauf_cd_AOA_{nr:02d}.csv", cd)
werte = {"status": "ok", "sweep_konfigurationen": 3}
for nr, (w, st, ab, wi, s) in enumerate([(-2, "ja", 2.5, 0.20, 0.0004), (0, "nein", 2.63, 0.21, 0.06),
                                         (2, "nein", 2.75, 0.22, 0.07)], 1):
    werte.update({f"konfig_{nr}_winkel_grad": w, f"konfig_{nr}_status": "ok",
                  f"konfig_{nr}_abtrieb": ab, f"konfig_{nr}_widerstand": wi,
                  f"konfig_{nr}_cl_streuung": 0.001 if st == "ja" else 0.02,
                  f"konfig_{nr}_cd_streuung": s, f"konfig_{nr}_stationaer": st})
schleife.schreibe_ergebnis(fall / schleife.ERGEBNISDATEI, werte)
res = "Iteration,Continuity,X-momentum\n" + "".join(
    f"{i:.0f},{10 ** (-3.2 * i / 4000):.4e},{10 ** (-3.5 * i / 4000):.4e}\n" for i in it)
(fall / "residuen.csv").write_text(res, encoding="utf-8")
lk = schleife.Laufkonfiguration(sweep_winkel=[-2, 0, 2], sweep_ziel_abtrieb=2.55,
                                schwankung_max=0.05, unruhe_klassen=True)
(fall / "gen_01_kandidat_01.txt").write_text(
    "anzahl_elemente = 3\n" + "\n".join(schleife.sweep_regel_zeilen(lk)) + "\n", encoding="utf-8")
schleife.sweep_datei_auswerten(fall)
neu = schleife.lies_ergebnis(fall / schleife.ERGEBNISDATEI)
pruefe("Klassen je Winkel in ERGEBNIS.txt: ruhig / periodisch / driftend",
       [neu.get(f"konfig_{i}_unruhe") for i in (1, 2, 3)] == ["ruhig", "periodisch", "driftend"],
       str([neu.get(f"konfig_{i}_unruhe") for i in (1, 2, 3)]))
pruefe("periodischer Winkel ist nutzbar, driftender nicht",
       neu.get("konfig_2_unruhe_nutzbar") == "ja" and neu.get("konfig_3_unruhe_nutzbar") == "nein")
pruefe("periodisch: Abtrieb = Mittel ueber ganze Schwingungen, Makro-Wert bleibt als *_makro",
       abs(neu["konfig_2_abtrieb"] - 2.625) < 0.01 and neu.get("konfig_2_abtrieb_makro") == 2.63,
       f"{neu.get('konfig_2_abtrieb')} / {neu.get('konfig_2_abtrieb_makro')}")
pruefe("Ziel 2,55 bei 0 Grad (periodisch) erreicht - frueher waere der Entwurf unzulaessig gewesen",
       neu.get("sweep_winkel_nutzbar") == "ja" and neu.get("sweep_zielverstoss") == 0.0
       and "periodisch" in str(neu.get("sweep_hinweise", "")), str(neu.get("sweep_hinweise", ""))[:160])
pruefe("Residuenabfall in Dekaden (kleinster ueber alle Gleichungen, hier 3,2)",
       abs(float(neu.get("residuen_abfall_dekaden", 0)) - 3.2) < 0.1, str(neu.get("residuen_abfall_dekaden")))
pruefe("winkel.ruhig folgt dem Urteil der Klassen",
       winkel.ruhig({"unruhe_nutzbar": "ja", "stationaer": "nein"}, 0.05)
       and not winkel.ruhig({"unruhe_nutzbar": "nein", "stationaer": "ja"}, 0.05))
lk_aus = schleife.Laufkonfiguration(sweep_winkel=[-2, 0, 2], sweep_ziel_abtrieb=2.55)
pruefe("ohne unruhe_klassen keine Zeilen in der Uebersicht (alte Laeufe unveraendert)",
       not any("unruhe" in z for z in schleife.sweep_regel_zeilen(lk_aus)))

# ----------------------------------------------------------------------
print("\n-- V8: Gurney-Flap")
pruefe("gebaut erst ab 0,3 % UND 1 mm",
       wing.gurney_hoehe_mm(0.2, 400) == 0.0 and wing.gurney_hoehe_mm(1.0, 80) == 0.0
       and abs(wing.gurney_hoehe_mm(1.5, 100) - 1.5) < 1e-12)
eg = dd_lauf.Einstellungen(name="G", bewertung="panel", gurney=True, gurney_max_prozent=2.0)
pg = dd_lauf.anlegen(eg, projekte=arbeit / "pg")
kg = json.loads((pg / "config.json").read_text(encoding="utf-8"))
ag = json.loads((pg / "aufbau.json").read_text(encoding="utf-8"))
gp = [p for p in kg["parameters"] if p["name"] == werkstatt.GURNEY_GEN]
pruefe("config.json: Parameter Gurney_Prozent 0-2 %, aufbau.json: Zusatzgen",
       len(gp) == 1 and gp[0]["maximum"] == 2.0 and ag["zusatzgene"][0]["name"] == werkstatt.GURNEY_GEN)
ng = [p["name"] for p in kg["parameters"]]
bg = dd_baubar.Baubarkeit(pg / "aufbau.json", ng, startgeneration_lesen=False)
xg = bg.zahlen(bg.start)
xg[ng.index(werkstatt.GURNEY_GEN)] = 1.7
x2, ber = bg.reparieren(xg, np.random.default_rng(1))
pruefe("Baubarkeit kennt das Zusatzgen und laesst es unveraendert",
       len(x2) == len(ng) and abs(x2[ng.index(werkstatt.GURNEY_GEN)] - 1.7) < 1e-12, ber.art)
og = arbeit / "kandidat_v8"
og.mkdir()
pg_datei = og / "Parameter.txt"
pg_datei.write_text("".join(f"{n}={v:.12g}\n" for n, v in zip(ng, xg)), encoding="utf-8")
werkstatt.kandidat_rechnen(pg / "aufbau.json", og, pg_datei, melden=lambda t: None)
werte_u = kern._werte(og)
pruefe("Uebersicht nennt Gurney am letzten Element (1,7 % der Sehne, oben)",
       werte_u.get("gurney_element") == "3" and werte_u.get("gurney_seite") == "oben"
       and float(werte_u.get("gurney_hoehe_mm", 0)) > 1.0, str({k: v for k, v in werte_u.items()
                                                               if k.startswith("gurney")}))
erbgut = json.loads((og / "erbgut.json").read_text(encoding="utf-8"))
pruefe("erbgut.json merkt sich das Zusatzgen", erbgut.get("zusatzgene", {}).get(werkstatt.GURNEY_GEN) == 1.7)
step = kern.geometrie_aus_ordner(og)
from OCP.STEPControl import STEPControl_Reader  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
leser = STEPControl_Reader()
leser.ReadFile(str(step))
leser.TransferRoots()
form = leser.OneShape()


def _zaehlen(art):
    n, s = 0, TopExp_Explorer(form, art)
    while s.More():
        n += 1
        s.Next()
    return n


pruefe("STEP: drei Koerper - die Leiste ist mit dem letzten Element EIN Koerper",
       _zaehlen(TopAbs_SOLID) == 3, f"{_zaehlen(TopAbs_SOLID)} Koerper")
konturen, _ = kern.konturen_aus_ordner(og)
letzte, je, scharf = konturen[-1]
umriss = wing.gurney_punkte(letzte, je, scharf, float(werte_u["gurney_hoehe_mm"]))
_abst = np.linalg.norm(umriss - umriss[0], axis=1)
pruefe("Leiste steht so hoch wie verlangt (eine Ecke genau h ueber der Hinterkante)",
       np.min(np.abs(_abst - float(werte_u["gurney_hoehe_mm"]))) < 1e-6, f"{np.round(_abst, 3)}")
bericht = abgleich.vergleiche(og, step)
pruefe("Abgleich besteht mit Gurney (Leiste aus dem Konturvergleich ausgenommen)",
       bericht.bestanden and any("Gurney" in m for m in bericht.hinweise),
       "; ".join(bericht.meldungen + bericht.hinweise)[:200])
og0 = arbeit / "kandidat_v8_aus"
og0.mkdir()
xg[ng.index(werkstatt.GURNEY_GEN)] = 0.1
(og0 / "Parameter.txt").write_text("".join(f"{n}={v:.12g}\n" for n, v in zip(ng, xg)), encoding="utf-8")
werkstatt.kandidat_rechnen(pg / "aufbau.json", og0, og0 / "Parameter.txt", melden=lambda t: None)
pruefe("unter 0,3 %: keine Leiste (Gurney 'aus')", kern.gurney_aus_werten(kern._werte(og0)) is None)

# ----------------------------------------------------------------------
print("\n-- HPC-Tests (tools/hpc_tests.py, mit Panelverfahren statt Star)")
import shutil  # noqa: E402
sys.path.insert(0, str(WURZEL / "tools"))
import hpc_tests  # noqa: E402
lauf = arbeit / "lauf_v5" / "21-11-2026_08-52-14_Optimization"
var = lauf / "02_Prozessdateien" / "01_Varianten" / "OPT_G005_CHILD_0005"
var.mkdir(parents=True)
shutil.copy(ordner / schleife.ERGEBNISDATEI, var / schleife.ERGEBNISDATEI)
(lauf / "03_Ergebnisse").mkdir()
with open(lauf / "03_Ergebnisse" / "evaluations.csv", "w", encoding="utf-8") as f:
    f.write("candidate_id;" + ";".join(namen) + ";C_D;feasible;status\n")
    f.write("OPT_G005_CHILD_0005;" + ";".join(f"{v:.12g}" for v in b.zahlen(b.start))
            + f";{post['C_D']};True;completed\n")
for t in ("B6", "B7", "B8", "A3"):
    hpc_tests.main(["--test", t, "--aufbau", str(proj / "aufbau.json"), "--lauf", str(lauf),
                    "--kandidaten", "G005_CHILD_0005", "--bewertung", "panel", "--parallel", "2"])
hz = lambda t: list(__import__("csv").DictReader(open(lauf / "05_HPC_Tests" / t / f"Ergebnis_{t}.csv",
                                                       encoding="utf-8-sig"), delimiter=";"))
b6 = hz("B6")
pruefe("B6: netzrezept mit 10 Bodenschichten im Variantenordner, je Winkel eine Zeile",
       (lauf / "05_HPC_Tests" / "B6" / "OPT_G005_CHILD_0005_boden10" / "netzrezept.txt").exists()
       and "regel_prism_schichten.Ground = 10" in (lauf / "05_HPC_Tests" / "B6" / "OPT_G005_CHILD_0005_boden10"
                                                   / "netzrezept.txt").read_text() and len(b6) == 5)
pruefe("B6: Vergleich mit dem Lauf je Winkel (Panel ignoriert das Netz -> 0 %)",
       all(z["Aenderung_C_L_Prozent"] in ("+0.00", "-0.00") for z in b6), str([z["Aenderung_C_L_Prozent"] for z in b6]))
b8 = hz("B8")
u8 = kern._werte(next((lauf / "05_HPC_Tests" / "B8").glob("*_gurney2")) / "Daten")
pruefe("B8: zwei Varianten, Gurney 2 % steht in der Uebersicht",
       {z["Variante"] for z in b8} == {"gurney1", "gurney2"} and u8.get("gurney_prozent") == "2",
       str({k: v for k, v in u8.items() if k.startswith("gurney")}))
p7 = (next((lauf / "05_HPC_Tests" / "B7").glob("*_hk05")) / "Parameter.txt").read_text()
pruefe("B7: Hinterkantendicke in Parameter.txt auf 0,5 mm (Anteil der Sehne)",
       all(0.0005 < float(z.split("=")[1]) < 0.01 for z in p7.splitlines() if "Hinterkantendicke" in z), p7[:0])
pruefe("A3: je Kernzahl eine eigene config (8/16/32)",
       all((WURZEL / "config" / f"_hpc_test_A3_k{k:02d}.yaml").exists() for k in (8, 16, 32)))
for k in (8, 16, 32):
    (WURZEL / "config" / f"_hpc_test_A3_k{k:02d}.yaml").unlink(missing_ok=True)

print("\n-- V4 nachtraeglich fuer einen fertigen Lauf (tools/unruhe_nachrechnen.py)")
import unruhe_nachrechnen  # noqa: E402
lauf4 = arbeit / "lauf_v4test"
shutil.copytree(fall, lauf4 / "02_Prozessdateien" / "01_Varianten" / "OPT_G001_CHILD_0001")
unruhe_nachrechnen.main([str(lauf4)])
zv = list(__import__("csv").DictReader(open(lauf4 / "05_Unruhe_V4" / "Unruhe_je_Variante.csv",
                                            encoding="utf-8-sig"), delimiter=";"))
pruefe("vorher unzulaessig (0 Grad unruhig), mit V4 zulaessig (0 Grad periodisch)",
       len(zv) == 1 and zv[0]["zulaessig_vorher"] == "nein" and zv[0]["zulaessig_V4"] == "ja", str(zv))

print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if all(ergebnisse) else 1)
