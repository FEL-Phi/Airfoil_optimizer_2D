"""Pruefung: Werkzeug 23b - Entscheidungen Marco 23.11.2026, 12:55.

  V3   Pareto-Lauf ohne Latte: NSGA-II, Ziele C_D und C_L, Bedingungen Baubar
       und Nutzbar, Winkel = nutzbarer Winkel mit dem meisten Abtrieb;
       Untergrenze nur als Schalter
  Hoehe  Bodenabstand je Lauf einstellbar (Kipppunkt)
  V12  Kantenradien nach T 2.4.1: Nase vorn >= 3 mm (aufgedickt), Hinterkante
       hinten >= 2 mm dick und halbrund (STEP-Bogen), Gurney-Spitze rund
  V7   Stufe 2 (Gen-Sperre): Formen einfrieren, Lage und Form_Nr frei
  dazu B5 ohne eigene Basis-Kopie, B10 (Kantenradien) im HPC-Testplan
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))

from fse_aero import (abgleich, dd_baubar, dd_lauf, geometry, kern, parametrization,  # noqa: E402
                      schleife, stufe2, werkstatt, wing, winkel)

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


arbeit = Path(tempfile.mkdtemp(prefix="fse_23b_"))
cfg, _ = dd_lauf._konfiguration(None)
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))

# ----------------------------------------------------------------------
print("-- V3: Wahl des Winkels ohne Ziel (Pareto)")
konfig = [{"winkel_grad": w, "status": "ok", "abtrieb": a, "widerstand": d, "stationaer": "ja"}
          for w, a, d in ((-6, 2.0, 0.10), (-4, 2.3, 0.12), (-2, 2.5, 0.14), (0, 2.6, 0.17),
                          (2, 2.4, 0.22))]
w = winkel.waehlen(konfig, None, 1.5)
pruefe("nutzbarer Winkel mit dem meisten Abtrieb (Abloesung bei 0 Grad, 1,5 Grad Abstand -> -1,5)",
       w is not None and w.zulaessig and abs(float(w.punkt["winkel_grad"]) + 1.5) < 1e-9
       and abs(w.abtrieb_nutzbar - 2.525) < 1e-9, f"{w.punkt['winkel_grad'] if w else None}, "
                                                  f"{w.abtrieb_nutzbar if w else None}")
unruhig = [dict(k, stationaer="nein") for k in konfig]
wu = winkel.waehlen(unruhig, None, 1.5)
pruefe("ohne nutzbaren Winkel: unzulaessig, Verstoss genau 1",
       wu is not None and not wu.zulaessig and abs(wu.verstoss - 1.0) < 1e-12)
werte = {f"konfig_{i}_{k}": v for i, kf in enumerate(konfig, start=1) for k, v in kf.items()}
werte["sweep_konfigurationen"] = len(konfig)
neu = schleife.sweep_auswerten(werte, wahl="pareto")
pruefe("sweep_auswerten(pareto): sweep_wahl, Verstoss 0, Bewertung = nutzbarer Abtrieb",
       neu.get("sweep_wahl") == "pareto" and neu.get("sweep_zielverstoss") == 0.0
       and abs(neu.get("sweep_abtrieb_bewertung", 0) - 2.525) < 1e-6
       and "sweep_ziel_abtrieb" not in neu, str({k: neu.get(k) for k in ("sweep_wahl", "sweep_zielverstoss",
                                                                          "sweep_abtrieb_bewertung")}))
lk_p = schleife.Laufkonfiguration(sweep_winkel=[-2, 0, 2], sweep_wahl="pareto", unruhe_klassen=True)
zeilen = schleife.sweep_regel_zeilen(lk_p)
pruefe("Uebersicht schreibt die Pareto-Regel (sweep_wahl = pareto, kein Ziel)",
       "sweep_wahl = pareto" in zeilen and not any(z.startswith("sweep_ziel_abtrieb") for z in zeilen))
pruefe("Pareto mit Ziel-Abtrieb wird abgelehnt",
       any("Pareto" in p for p in schleife.Laufkonfiguration(
           sweep_winkel=[-2, 0, 2], sweep_wahl="pareto", sweep_ziel_abtrieb=3.0).sweep_probleme()))

print("\n-- V3: Projekt (config.json)")
e = dd_lauf.Einstellungen(name="P", bewertung="panel", population=6, kinder=4, generationen=2)
pruefe("neue Laeufe: Pareto, ohne Untergrenze, Bodenabstand 45, Kantenradien an",
       e.optimierung == "pareto" and e.pareto_untergrenze == 0.0 and e.bodenabstand_mm == 45.0
       and e.kantenradien)
pp = dd_lauf.anlegen(e, projekte=arbeit / "p")
kp = json.loads((pp / "config.json").read_text(encoding="utf-8"))
ap = json.loads((pp / "aufbau.json").read_text(encoding="utf-8"))
pruefe("NSGA-II, Ziele C_D und C_L (beide minimieren, C_L = -Abtrieb)",
       kp["optimizer"]["method"] == "nsga2"
       and [(o["name"], o["direction"]) for o in kp["objectives"]] == [("C_D", "minimize"),
                                                                       ("C_L", "minimize")])
pruefe("Bedingungen nur Baubar und Nutzbar (keine Latte), Zusatzwert Unnutzbar",
       [b["name"] for b in kp["constraints"]["items"]] == ["Baubar", "Nutzbar"]
       and "Unnutzbar" in kp["evaluation"]["additional_values"]
       and "C_L" not in kp["evaluation"]["additional_values"])
pruefe("aufbau.json: optimierung pareto, Laufkonfiguration ohne Ziel, Kantenradien an",
       ap["optimierung"] == "pareto" and ap["konfiguration"]["sweep_wahl"] == "pareto"
       and ap["konfiguration"]["sweep_ziel_abtrieb"] is None and ap["konfiguration"]["kantenradien"])
eu = dd_lauf.Einstellungen(name="PU", bewertung="panel", pareto_untergrenze=1.5)
ku = json.loads((dd_lauf.anlegen(eu, projekte=arbeit / "p") / "config.json").read_text(encoding="utf-8"))
pruefe("Schalter Untergrenze: zusaetzlich C_L <= -1,5",
       any(b["name"] == "Abtrieb_Untergrenze" and b["limit"] == -1.5 for b in ku["constraints"]["items"]))
ez = dd_lauf.Einstellungen(name="Z", bewertung="panel", optimierung="ziel", ziel_cl=2.5)
kz = json.loads((dd_lauf.anlegen(ez, projekte=arbeit / "p") / "config.json").read_text(encoding="utf-8"))
pruefe("optimierung ziel: wie bis zum 23.11. (GA, C_D, Bedingung Abtrieb >= 2,5)",
       kz["optimizer"]["method"] == "ga" and len(kz["objectives"]) == 1
       and kz["constraints"]["items"][0]["limit"] == -2.5)
alt = arbeit / "alt"
alt.mkdir()
(alt / dd_lauf.EINSTELLUNGEN).write_text(json.dumps({"name": "alt", "ziel_cl": 3.0}), encoding="utf-8")
ea = dd_lauf.Einstellungen.laden(alt)
pruefe("alte Projekte bleiben, wie sie gerechnet wurden (ziel, ohne Kantenradien)",
       ea.optimierung == "ziel" and not ea.kantenradien)

r_cli = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "CliP",
                        "--bewertung", "panel", "--projekte", str(arbeit / "cli")], capture_output=True, text=True)
r_cli2 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "CliZ",
                         "--bewertung", "panel", "--ziel-cl", "2", "--projekte", str(arbeit / "cli")],
                        capture_output=True, text=True)
m1 = json.loads((arbeit / "cli" / "CliP" / "config.json").read_text())["optimizer"]["method"] if r_cli.returncode == 0 else ""
m2 = json.loads((arbeit / "cli" / "CliZ" / "config.json").read_text())["optimizer"]["method"] if r_cli2.returncode == 0 else ""
pruefe("dd_projekt_anlegen.py: ohne Angabe Pareto, mit --ziel-cl wie bisher (GA)", m1 == "nsga2" and m2 == "ga",
       f"{m1} / {m2}")

print("\n-- Bodenabstand je Lauf (Kipppunkt)")
eh = dd_lauf.Einstellungen(name="H", bewertung="panel", bodenabstand_mm=55.0)
ah = json.loads((dd_lauf.anlegen(eh, projekte=arbeit / "p") / "aufbau.json").read_text(encoding="utf-8"))
pruefe("Bodenabstand 55 mm steht in der Laufkonfiguration", ah["konfiguration"]["bodenabstand_mm"] == 55.0)
pruefe("unter 30 mm (T 2.2.1) abgelehnt",
       any("Bodenabstand" in p for p in dd_lauf.Einstellungen(bodenabstand_mm=25.0).probleme()))

# ----------------------------------------------------------------------
print("\n-- V12: Nase >= 3 mm")
x = dna.x
t = 0.12
yt = 5 * t * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
naca = geometry.ProcessedAirfoil(name="NACA0012", source_file="", x=x, y_upper=yt, y_lower=-yt)
pruefe("NACA 0012: Nasenradius 1,1019 t^2 (Anpassung)",
       abs(geometry.leading_edge_radius(naca) - 1.1019 * t * t) < 0.03 * 1.1019 * t * t)
rng = np.random.default_rng(3)
r_neu, aend, hinten_gleich = [], [], True
for _ in range(100):
    lat = np.array([rng.uniform(lo, hi) for lo, hi in dna.latent_bounds])
    f = dna.profile(np.concatenate([lat, [0.005]]))
    g = geometry.nase_mindestradius(f, 3.0 / 200.0)
    r_neu.append(geometry.nasenradius(g, 3.0 / 200.0) * 200.0)
    aend.append(float(np.max(np.abs(g.y_upper - f.y_upper))) * 200.0)
    hinten_gleich &= np.allclose(g.y_upper[x >= 0.1], f.y_upper[x >= 0.1])
pruefe("100 Zufallsprofile (200 mm): danach alle Nasen >= 3 mm (Anpassung und oertlicher Kreis)",
       min(r_neu) >= 3.0 - 1e-6, f"min {min(r_neu):.3f} mm")
pruefe("nur die vorderen 10 % aendern sich", hinten_gleich, f"groesste Aenderung {max(aend):.2f} mm")

print("\n-- V12: Elemente, Uebersicht, STEP, Abgleich")
bk = dd_baubar.Baubarkeit(pp / "aufbau.json", [p["name"] for p in kp["parameters"]],
                          startgeneration_lesen=False)
elemente = bk.erbgut.zu_elementen(bk.start)
pruefe("vorderstes Element mit Nase 3 mm, letztes mit Hinterkante 2 mm, die anderen ohne",
       elemente[0].nase_min_mm == 3.0 and elemente[-1].hinterkante_min_mm == 2.0
       and elemente[1].nase_min_mm == 0.0 and elemente[0].hinterkante_min_mm == 0.0)
platziert = wing.assemble(dna, elemente, True, bk.main)
dicke = float(platziert[-1].profile.y_upper[-1] - platziert[-1].profile.y_lower[-1]) \
    * float(platziert[-1].element.chord_mm)
pruefe("Hinterkante des letzten Elements mindestens 2 mm dick", abs(dicke) >= 2.0 - 1e-6, f"{abs(dicke):.3f} mm")
ok = arbeit / "kandidat_v12"
ok.mkdir()
namen = [p["name"] for p in kp["parameters"]]
(ok / "Parameter.txt").write_text("".join(f"{n}={v:.12g}\n" for n, v in zip(namen, bk.zahlen(bk.start))),
                                  encoding="utf-8")
post = werkstatt.kandidat_rechnen(pp / "aufbau.json", ok, ok / "Parameter.txt", melden=lambda t: None)
u = kern._werte(ok)
pruefe("Uebersicht: hinterkante_rund_element = 3, Nase >= 3 mm, Dicke >= 2 mm",
       u.get("hinterkante_rund_element") == "3" and float(u["kante_nase_radius_mm"]) >= 3.0 - 1e-3
       and float(u["hinterkante_dicke_mm"]) >= 2.0 - 1e-6,
       str({k: v for k, v in u.items() if "kante" in k}))
pruefe("Postprocessing (Pareto) mit Unnutzbar", "Unnutzbar" in post and "C_L" in post, str(post))
step = kern.geometrie_aus_ordner(ok)
wolke = abgleich.lies_step(step)
konturen, _ = kern.konturen_aus_ordner(ok)
letzte, je, scharf = konturen[-1]
kappe = wing.kappe_punkte(letzte, je, scharf)
basis_mitte = 0.5 * (letzte[je - 1] + letzte[je])
nase = letzte[int(np.argmax(np.linalg.norm(letzte - basis_mitte, axis=1)))]
richtung = (basis_mitte - nase) / np.linalg.norm(basis_mitte - nase)
nah = wolke[np.linalg.norm(wolke - basis_mitte, axis=1) < 5.0]
ueberstand = float(np.max((nah - basis_mitte) @ richtung)) if len(nah) else 0.0
halb = 0.5 * float(np.linalg.norm(letzte[je - 1] - letzte[je]))
pruefe("STEP: Bogen steht um die halbe Hinterkantendicke ueber die Kante hinaus",
       abs(ueberstand - halb) < 0.05, f"{ueberstand:.3f} mm, soll {halb:.3f} mm")
bericht = abgleich.vergleiche(ok, step)
pruefe("Abgleich besteht (Bogen ausgenommen, Hinweis)",
       bericht.bestanden and any("Runde Hinterkante" in h for h in bericht.hinweise),
       "; ".join(bericht.meldungen + bericht.hinweise)[:200])
gr = wing.gurney_punkte(letzte, je, scharf, 4.0, 2.0, True, spitze_rund=True)
p0 = gr[0]
pruefe("Gurney mit runder Spitze: insgesamt so hoch wie verlangt (4 mm)",
       abs(float(np.max(np.linalg.norm(gr - p0, axis=1))) - np.hypot(4.0, 1.0)) < 0.2
       and len(gr) > 8, f"{len(gr)} Punkte")
e_aus = dd_lauf.Einstellungen(name="ohneV12", bewertung="panel", kantenradien=False, optimierung="ziel")
pa = dd_lauf.anlegen(e_aus, projekte=arbeit / "p")
oa = arbeit / "kandidat_ohne"
oa.mkdir()
ka = json.loads((pa / "config.json").read_text(encoding="utf-8"))
ba = dd_baubar.Baubarkeit(pa / "aufbau.json", [p["name"] for p in ka["parameters"]], startgeneration_lesen=False)
(oa / "Parameter.txt").write_text("".join(f"{p['name']}={v:.12g}\n" for p, v in
                                          zip(ka["parameters"], ba.zahlen(ba.start))), encoding="utf-8")
werkstatt.kandidat_rechnen(pa / "aufbau.json", oa, oa / "Parameter.txt", melden=lambda t: None)
pruefe("ohne V12: keine Kanten-Zeilen, Hinterkante wie vorher",
       "hinterkante_rund_element" not in kern._werte(oa))

# ----------------------------------------------------------------------
print("\n-- V3 + V7: kleiner Pareto-Lauf, dann Stufe 2 (Panelverfahren)")
fw = arbeit / "dd_framework"
shutil.copytree(WURZEL / "dd_framework" / "01_Framework", fw / "01_Framework",
                ignore=shutil.ignore_patterns("__pycache__"))
(fw / "02_Projekte").mkdir()
shutil.copytree(pp, fw / "02_Projekte" / "P")
for datei in ("config.json",):
    t_ = (fw / "02_Projekte" / "P" / datei).read_text(encoding="utf-8")
    (fw / "02_Projekte" / "P" / datei).write_text(t_.replace(str(pp), str(fw / "02_Projekte" / "P")),
                                                  encoding="utf-8")
r = subprocess.run([sys.executable, "01_Framework/main.py", "--config", "02_Projekte/P/config.json"],
                   cwd=fw, capture_output=True, text=True, timeout=1500)
pruefe("Phis main.py rechnet den Pareto-Lauf durch", r.returncode == 0, (r.stdout + r.stderr)[-300:])
lauf = next((fw / "02_Projekte" / "P").glob("*_Optimization"), None)
erg = lauf / "03_Ergebnisse" if lauf else None
pruefe("Pareto.csv und Pareto.png geschrieben",
       erg is not None and (erg / "Pareto.csv").exists() and (erg / "Pareto.png").exists())
zeilen = list(csv.DictReader(open(erg / "evaluations.csv", encoding="utf-8-sig"), delimiter=";")) if erg else []
pruefe("14 Kandidaten, alle gerechnet, Spalte constraint_Nutzbar", len(zeilen) == 14 and all(
    z["status"] == "completed" for z in zeilen) and "constraint_Nutzbar_value" in zeilen[0])
import dd_hoehen  # noqa: E402
beste = dd_hoehen.beste_waehlen(zeilen, 3)
cls = [float(z["C_L"]) for z in beste]
pruefe("Mehrfachbewertung waehlt im Pareto-Lauf ueber die Reihe verteilt (meister Abtrieb zuerst)",
       len(beste) == 3 and cls == sorted(cls) and cls[0] == min(float(z["C_L"]) for z in zeilen), str(cls))

ziel2 = fw / "02_Projekte" / "P_Stufe2"
stufe2.anlegen(fw / "02_Projekte" / "P", lauf, ziel2, anzahl=4, population=6, kinder=4, generationen=2)
k2 = json.loads((ziel2 / "config.json").read_text(encoding="utf-8"))
a2 = json.loads((ziel2 / "aufbau.json").read_text(encoding="utf-8"))
frei = [p["name"] for p in k2["parameters"]]
pruefe("Stufe 2: frei sind 7 Lagegene (3 Winkel, 2x Overlap/Spalt) und Form_Nr",
       len(frei) == 8 and frei[-1] == stufe2.FORM_GEN
       and sum("Winkel" in n or "Anstellwinkel" in n for n in frei) == 3
       and sum("Overlap" in n for n in frei) == 2 and sum("Gap" in n for n in frei) == 2, str(frei))
pruefe("Stufe 2: 4 Formen eingefroren, Ziele wie im Quellprojekt, Mindestlaenge aus",
       len(a2["stufe2"]["formen"]) == 4 and k2["objectives"] == kp["objectives"]
       and a2["konfiguration"]["bauraum_min_laenge_mm"] == 0.0)
b2 = dd_baubar.Baubarkeit(ziel2 / "aufbau.json", frei, startgeneration_lesen=False)
x2 = b2.zahlen(b2.start)
x2[-1] = 2.4                                        # Form 3
g2 = b2.genom(x2)
form3 = np.array(a2["stufe2"]["formen"][2]["erbgut"])
fest = np.setdiff1d(np.arange(len(g2)), b2.frei)
pruefe("Form_Nr 2,4 -> Form 3: alle festen Gene von Form 3", np.allclose(g2[fest], form3[fest]))
r2 = subprocess.run([sys.executable, "01_Framework/main.py", "--config", "02_Projekte/P_Stufe2/config.json"],
                    cwd=fw, capture_output=True, text=True, timeout=1500)
pruefe("Stufe-2-Lauf rechnet durch", r2.returncode == 0, (r2.stdout + r2.stderr)[-300:])
lauf2 = next(ziel2.glob("*_Optimization"), None)
z2 = list(csv.DictReader(open(lauf2 / "03_Ergebnisse" / "evaluations.csv", encoding="utf-8-sig"),
                         delimiter=";")) if lauf2 else []
formen = {stufe2.form_index(float(z[stufe2.FORM_GEN]), 4) for z in z2}
pruefe("alle gerechnet, mehrere Formen im Lauf", len(z2) == 14 and all(z["status"] == "completed" for z in z2)
       and len(formen) >= 2, str(sorted(formen)))
eb = next(lauf2.glob("**/erbgut.json"), None) if lauf2 else None
pruefe("erbgut.json nennt die Form", eb is not None and "form" in json.loads(eb.read_text(encoding="utf-8")))

print("\n-- 23c: Kipppunkt in der Mehrfachbewertung (seit 23.11. 16:29 nur mit --kipppunkt)")
import dd_hoehen  # noqa: E402,F811
import inspect  # noqa: E402


def _cl(h, w):                      # Gipfel 52 mm beim Lauf-Winkel, 55 mm beim Bremswinkel
    g = 52 + 3 * (w + 2)
    return 2.6 - (0.0004 * (h - g) ** 2 if h >= g else 0.004 * (g - h) ** 2) + 0.05 * (w + 2)


pruefe("Standard-Hoehen wieder 30, 35, 40, 45, 55, 65, 70, 90 mm (Kipppunkt raus)",
       [float(h) for h in dd_hoehen.HOEHEN_STANDARD.split(",")] == [30, 35, 40, 45, 55, 65, 70, 90])
pruefe("Kipppunkt ist ein Schalter und standardmaessig aus",
       "--kipppunkt" in inspect.getsource(dd_hoehen.main)
       and "mit_kipppunkt: bool = False" in inspect.getsource(dd_hoehen.zusammenfassen))
hoehen_k = [30.0, 35.0, 40.0, 45.0, 50.0, 55.0, 60.0, 65.0, 70.0, 90.0]
mat_k = [{"Kandidat": "K1", "tiefster_Punkt_mm": f"{h:g}", "Winkel_grad": f"{w:+g}",
          "C_L": f"{_cl(h, w):.5f}", "C_D": "0.15000", "Klasse": "ruhig"}
         for h in hoehen_k for w in (-2, -1, 0)]
kk = dd_hoehen.kipppunkt([{"candidate_id": "K1", "Winkel_grad": "-2"}], mat_k, 45.0, None)[0]
pruefe("Gipfel gefunden (52 mm, Bremswinkel 55 mm; Schaetzung eher etwas hoeher)",
       50.0 <= float(kk["Gipfel_mm"]) <= 56.0 and 53.0 <= float(kk["Gipfel_Bremswinkel_mm"]) <= 59.0,
       f"{kk['Gipfel_mm']} / {kk['Gipfel_Bremswinkel_mm']}")
pruefe("Vorschlag: Gipfel beim Bremsen + 5 mm, auf 5 mm aufgerundet (60 oder 65 mm)",
       kk["Vorschlag_Bodenabstand_mm"] in ("60", "65") and float(kk["Bremsen_beim_Vorschlag_Prozent"]) > -2.0,
       f"{kk['Vorschlag_Bodenabstand_mm']} mm, Bremsen {kk['Bremsen_beim_Vorschlag_Prozent']} %")
br_k = dd_hoehen.bremsfall([{"candidate_id": "K1", "Winkel_grad": "-2"}], mat_k, 47.5, None)[0]
pruefe("Bremsfall auch bei einer Lauf-Hoehe zwischen zwei gerechneten Hoehen (47,5 mm)",
       br_k["C_L_normal"] != "" and br_k["C_L_bremsen"] != "")
mat_f = [{"Kandidat": "K2", "tiefster_Punkt_mm": f"{h:g}", "Winkel_grad": f"{w:+g}",
          "C_L": f"{3 - 0.01 * h:.5f}", "C_D": "0.15", "Klasse": "ruhig"} for h in hoehen_k for w in (-2, -1, 0)]
kf = dd_hoehen.kipppunkt([{"candidate_id": "K2", "Winkel_grad": "-2"}], mat_f, 45.0, None)[0]
pruefe("Kurve ohne Gipfel im Bereich: Hinweis, Lauf-Hoehe bleibt",
       "flache Seite" in kf["Hinweis"] and kf["Vorschlag_Bodenabstand_mm"] == "45")
from fse_aero import hpc as hpc_modul  # noqa: E402
import inspect  # noqa: E402
pruefe("HPC-Job bleibt auf einem Knoten (#SBATCH --nodes=1)",
       "--nodes=1" in inspect.getsource(hpc_modul))

print("\n-- 23c: HPC-Tests vergleichen mit B0 (gleiche Basis), A2 mit der Basis des Laufs")
import hpc_tests  # noqa: E402,F811
(fw / "02_Projekte" / "P" / "lauf_einstellungen.json").write_text(
    json.dumps({"sim": "C:\\x\\99_Arbeitsstaende\\2D_Sim\\2D_Basis_Frontfluegel_v1.sim"}), encoding="utf-8")
pruefe("Basis des Laufs aus lauf_einstellungen.json",
       hpc_tests.lauf_basis(fw / "02_Projekte" / "P" / "aufbau.json") == "2D_Basis_Frontfluegel_v1.sim")
so = arbeit / "03_Simulation"
(so / "99_Arbeitsstaende" / "2D_Sim").mkdir(parents=True)
(so / "99_Arbeitsstaende" / "2D_Sim" / "2D_Basis_Frontfluegel_v1.sim").write_text("x")
pruefe("A2 findet die Basis des Laufs in 03_Simulation",
       hpc_tests.basis_finden("2D_Basis_Frontfluegel_v1.sim", str(so)) is not None
       and hpc_tests.TESTS["A2"].basis_wie_lauf)
kid = zeilen[0]["candidate_id"]
for t in ("B7", "B0"):
    rr = subprocess.run([sys.executable, str(WURZEL / "tools" / "hpc_tests.py"), "--test", t,
                         "--aufbau", str(fw / "02_Projekte" / "P" / "aufbau.json"), "--lauf", str(lauf),
                         "--kandidaten", kid, "--bewertung", "panel"], capture_output=True, text=True,
                        timeout=600)
txt7 = (lauf / "05_HPC_Tests" / "B7" / "Ergebnis_B7.txt").read_text(encoding="utf-8")
pruefe("B7 ohne B0: Vergleich mit dem Lauf, Warnung wegen anderer Basis oder Basis genannt",
       "Lauf" in txt7)
rr = subprocess.run([sys.executable, str(WURZEL / "tools" / "hpc_tests.py"), "--test", "B7",
                     "--aufbau", str(fw / "02_Projekte" / "P" / "aufbau.json"), "--lauf", str(lauf),
                     "--kandidaten", kid, "--bewertung", "panel"], capture_output=True, text=True, timeout=600)
txt7 = (lauf / "05_HPC_Tests" / "B7" / "Ergebnis_B7.txt").read_text(encoding="utf-8")
pruefe("B7 nach B0: verglichen mit B0 (gleiche Basis)", "Verglichen mit B0" in txt7, txt7.splitlines()[3][:90])

print("\n-- HPC-Testplan")
import hpc_tests  # noqa: E402
pruefe("B5 braucht keine eigene Basis-Kopie mehr (Basis rechnet schon mit Gamma-Transition)",
       not hpc_tests.TESTS["B5"].braucht_basis)
pruefe("B10 (Kantenradien) im Testplan", "B10" in hpc_tests.TESTS
       and hpc_tests.TESTS["B10"].varianten["kanten"]["kantenradien"] is True)

print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if all(ergebnisse) else 1)
