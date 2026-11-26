"""Pruefung: Phis Framework in unserer Fassung (dd_framework) + Werkstatt.

1. Die DD-Erweiterung: Zusatzwerte in Postprocessing.txt (C_L) fuer die
   Constraints - und dass unbekannte Namen weiter ein Fehler sind.
2. Die Gen-Namen und config.json/aufbau.json eines Projekts.
3. Baubarkeit (18.11.2026): Anfangspopulation nur baubar, Kinder
   repariert (Sehnen kuerzen, Overlap/Spalt verschieben), sonst neu gezogen.
4. Ein ganzer kleiner Lauf: Phis Optimierer -> Werkstatt (Panelverfahren
   statt Star-CCM+) -> Postprocessing.txt -> evaluations.csv - jetzt nur
   noch mit baubaren Kandidaten.

Ohne pymoo wird Teil 3 uebersprungen.
"""
import csv
import re
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "dd_framework" / "01_Framework" / "framework_files"))

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


arbeit = Path(tempfile.mkdtemp(prefix="fse_dd_"))

print("-- DD-Erweiterung: Zusatzwerte in Postprocessing.txt")
import constraint_manager  # noqa: E402
import evaluation_manager  # noqa: E402

pp = arbeit / "Postprocessing.txt"
pp.write_text("C_D=0.05\nC_L=-2.5\nGeometrie=0\n", encoding="utf-8")
ziele, zusatz = evaluation_manager.read_postprocessing_values(pp, ["C_D"], ["C_L", "Geometrie"])
pruefe("Ziel C_D und Zusatzwerte C_L, Geometrie gelesen",
       ziele == {"C_D": 0.05} and zusatz == {"C_L": -2.5, "Geometrie": 0.0})
try:
    evaluation_manager.read_postprocessing_file(pp, ["C_D"])
    pruefe("ohne Freigabe bleibt ein Zusatzwert ein Fehler (wie im Original)", False)
except ValueError:
    pruefe("ohne Freigabe bleibt ein Zusatzwert ein Fehler (wie im Original)", True)
spec = constraint_manager.load_constraint_specs({"constraints": {"enabled": True, "items": [
    {"name": "Abtrieb", "type": "hard", "source": "postprocessing", "value_name": "C_L",
     "operator": "<=", "limit": -3.0, "violation_scale": 3.0}]}})
kandidat = {"id": "x", "postprocessing_file": str(pp), "status": "ok"}
evaluation_manager.evaluate_candidates([kandidat], ["C_D"], spec, ["C_L", "Geometrie"])
pruefe("Constraint C_L <= -3 bei C_L = -2,5: verletzt, Verstoss 0,5/3",
       kandidat["status"] == "completed" and kandidat["feasible"] is False
       and abs(kandidat["total_constraint_violation"] - 0.5 / 3) < 1e-9,
       f"{kandidat.get('total_constraint_violation')}")

print("\n-- Projekt anlegen (Gen-Namen, config.json, aufbau.json)")
projekte = arbeit / "02_Projekte"
r = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "Probe",
                    "--bewertung", "panel", "--ziel-cl", "2", "--population", "4",
                    "--kinder", "2", "--generationen", "1", "--projekte", str(projekte)],
                   capture_output=True, text=True)
pruefe("dd_projekt_anlegen.py laeuft", r.returncode == 0, (r.stderr or "")[-200:])
cfgj = json.loads((projekte / "Probe" / "config.json").read_text(encoding="utf-8"))
aufbau = json.loads((projekte / "Probe" / "aufbau.json").read_text(encoding="utf-8"))
namen = [p["name"] for p in cfgj["parameters"]]
pruefe("49 von 51 Genen werden optimiert (Main-Overlap, -Spalt fest; Main-Winkel frei), Namen eindeutig",
       len(set(namen)) == len(namen) == 49 and "E1_Hauptelement_Anstellwinkel_grad" in namen
       and len(aufbau["gen_namen"]) == 51, str(len(namen)))
r3 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "Fest",
                     "--bewertung", "panel", "--main-winkel-fest", "--projekte", str(arbeit / "p3")],
                    capture_output=True, text=True)
namen_fest = [p["name"] for p in json.loads((arbeit / "p3" / "Fest" / "config.json").read_text(
    encoding="utf-8"))["parameters"]] if r3.returncode == 0 else []
pruefe("--main-winkel-fest: 48 Gene, Main-Winkel fest auf 0 (wie bis 17.11.)",
       len(namen_fest) == 48 and "E1_Hauptelement_Anstellwinkel_grad" not in namen_fest)
pruefe("Flap-Sehnen hoechstens 100 % des Hauptelements (V6, 23.11.; 19.11.: 110 %)",
       all(p["maximum"] == 100.0 for p in cfgj["parameters"]
           if p["name"].startswith(("E2_", "E3_")) and "Sehne" in p["name"])
       and any(p["name"].startswith("E2_") and "Sehne" in p["name"] for p in cfgj["parameters"]))
pruefe("Grenzen (V6, 23.11.): Overlap 0-25 mm, Spalt 3-20 mm",
       any(p["name"] == "E2_Flap_1_Overlap_mm" and p["minimum"] == 0 and p["maximum"] == 25
           for p in cfgj["parameters"])
       and any(p["name"] == "E2_Flap_1_Slot_Gap_mm" and p["minimum"] == 3 and p["maximum"] == 20
               for p in cfgj["parameters"]))
pruefe("Winkel relativ: Haupt -5..20, Flaps 5..25 zum Vorgaenger (V6, 23.11.)",
       any(p["name"] == "E1_Hauptelement_Anstellwinkel_grad" and p["minimum"] == -5
           and p["maximum"] == 20 for p in cfgj["parameters"])
       and any(p["name"] == "E3_Flap_2_Winkel_zum_Vorgaenger_grad" and p["minimum"] == 5
               and p["maximum"] == 25 for p in cfgj["parameters"])
       and aufbau["konfiguration"]["winkel_relativ"] is True)

print("\n-- Winkel relativ zum Nachbarn (19.11.2026)")
from fse_aero import dd_lauf, optimize, parametrization, schleife, wing  # noqa: E402
import numpy as np  # noqa: E402
_dna = parametrization.ProfileDNA.load(WURZEL / "data" / "profil_dna.npz") \
    if (WURZEL / "data" / "profil_dna.npz").exists() else None
if _dna is None:
    from fse_aero import config as _c
    _cfg = _c.load(None, root=WURZEL)
    _dna = parametrization.ProfileDNA.load(_cfg.path("pfade.modell"))
for slats in (0, 1):
    _lk = schleife.Laufkonfiguration(elemente=3 + slats, slats=slats, winkel_relativ=True)
    _saat, _m = wing.default_wing(_dna, count=3 + slats, space=_lk.bauraum(), slats=slats)
    _eg = optimize.Erbgut(dna=_dna, space=_lk.bauraum(), anzahl=3 + slats, main_index=_m,
                          grenzen=_lk.grenzen(), namen=tuple(e.name for e in _saat))
    _g = _eg.von_elementen(_saat)
    _zurueck = [e.angle_deg for e in _eg.zu_elementen(_g)]
    pruefe(f"Relativ hin und zurueck ergibt dieselben Winkel ({slats} Slat)",
           np.allclose(_zurueck, [e.angle_deg for e in _saat]),
           f"{[round(w, 2) for w in _zurueck]}")
    _rng = np.random.default_rng(3)
    _u, _o = _eg.bereiche()
    _kaskade = True
    for _ in range(200):
        _w = _eg.absolute_winkel(_rng.uniform(_u, _o))
        _kaskade &= all(_w[i + 1] - _w[i] >= 5.0 - 1e-9 for i in range(_m, len(_w) - 1))
    pruefe(f"Jeder Zufallsentwurf ist eine Kaskade (Flaps je >= 5 Grad steiler, {slats} Slat)",
           _kaskade)

print("\n-- Startgeneration im AeroTool (19.11.2026)")
_e = dd_lauf.Einstellungen(name="Vorschau", population=4, bewertung="panel")
_proj = dd_lauf.anlegen(_e, projekte=arbeit / "p_vorschau")
_sg = dd_lauf.Startgeneration(_proj)
_sg.erzeugen()
pruefe("4 Entwuerfe, der erste ist der Startentwurf, alle baubar",
       len(_sg.entwuerfe) == 4 and _sg.entwuerfe[0].herkunft == "Startentwurf"
       and all(_sg.geometrie(x)[1] == 0.0 for x in _sg.entwuerfe))
pruefe("lauf_einstellungen.json gespeichert und wieder lesbar",
       dd_lauf.Einstellungen.laden(_proj).spalt_mm == (3.0, 20.0))
_lp = _proj / "19-11-2026_04-45-51_Optimization" / "02_Prozessdateien"
_lp.mkdir(parents=True)
(_lp / "LOG").write_text(
    "Ausführung gestartet: 2026-11-19T04:45:51+01:00\n"
    "Kandidat 'OPT_G000_INITIAL_0001': Starte externen Prozess 'simulation'.\n"
    "[1/4] Kandidat 'OPT_G000_INITIAL_0001' abgeschlossen: completed.\n"
    "Kandidat 'OPT_G000_INITIAL_0002': Starte externen Prozess 'simulation'.\n"
    "[2/4] Kandidat 'OPT_G000_INITIAL_0002' abgeschlossen: failed.\n"
    "Kandidat 'OPT_G000_INITIAL_0003': Starte externen Prozess 'simulation'.\n", encoding="utf-8")
from datetime import datetime as _dt  # noqa: E402
_st = dd_lauf.status(_proj, jetzt=_dt.fromisoformat("2026-11-19T05:45:51+01:00").timestamp())
pruefe("Status aus dem LOG: 2 von 16 fertig, 1 gescheitert, aktuell INITIAL_0003, Restzeit",
       _st.fertig == 2 and _st.gescheitert == 1 and _st.aktuell == "OPT_G000_INITIAL_0003"
       and _st.gesamt == 16 and abs(_st.restzeit_s - 7 * 3600) < 1 and not _st.beendet, _st.text)
import shutil as _sh  # noqa: E402
_sh.rmtree(_proj / "19-11-2026_04-45-51_Optimization")
_sg.entwuerfe[2] = _sg.startentwurf()
_sg.entwuerfe[2].herkunft = "von Hand"
_sg.speichern()
from fse_aero import dd_baubar as _db  # noqa: E402
_namen_v = [p["name"] for p in json.loads((_proj / "config.json").read_text(
    encoding="utf-8"))["parameters"]]
_b = _db.Baubarkeit(_proj / "aufbau.json", _namen_v)
_vor = np.random.default_rng(1).uniform(_b.f_unten, _b.f_oben, (4, len(_namen_v)))
_pop, _info = _b.startpopulation(_vor, np.random.default_rng(2))
pruefe("Der Haken uebernimmt startgeneration.json genau so (Platz 3 = Startentwurf)",
       _info["vorgegeben"] == 4 and np.allclose(_pop[2], _sg.entwuerfe[2].werte)
       and np.allclose(_pop[1], _sg.entwuerfe[1].werte), str(_info))
_alt_lauf = arbeit / "alt" / "gen_001" / "kandidat_01"
_alt_lauf.mkdir(parents=True)
_lk_alt = schleife.Laufkonfiguration(elemente=3)
(_alt_lauf.parent.parent / "lauf.json").write_text(json.dumps(
    {"konfiguration": {"elemente": 3, "slats": 0}, "namen": ["Hauptelement", "Flap 1", "Flap 2"]}),
    encoding="utf-8")
_saat3, _m3 = wing.default_wing(_dna, count=3, space=_lk_alt.bauraum())
_saat3[1].angle_deg, _saat3[2].angle_deg = 14.0, 30.0
_eg_alt = optimize.Erbgut(dna=_dna, space=_lk_alt.bauraum(), anzahl=3, main_index=_m3,
                          grenzen=_lk_alt.grenzen())
(_alt_lauf / "erbgut.json").write_text(json.dumps(
    {"erbgut": [float(v) for v in _eg_alt.von_elementen(_saat3)]}), encoding="utf-8")
_bek = _sg.bekannt(_alt_lauf)
_w = _sg.kennzahlen(_bek)["winkel"]
pruefe("Bekannter Fluegel (alter Lauf, Winkel absolut) wird richtig umgerechnet",
       np.allclose(_w, [_saat3[0].angle_deg, 14.0, 30.0], atol=1e-6)
       and _bek.herkunft.startswith("G01-K01"), f"{_w} {_bek.herkunft} {_bek.hinweis}")

pruefe("Constraints Abtrieb (C_L <= -2) und Baubar (Geometrie <= 0)",
       [(c["value_name"], c["limit"]) for c in cfgj["constraints"]["items"]]
       == [("C_L", -2.0), ("Geometrie", 0.0)])
haken = cfgj["optimizer"].get("dd_baubarkeit", {})
pruefe("Baubarkeit eingetragen (Werkzeug, Modul, aufbau.json)",
       haken.get("enabled") is True and haken.get("modul") == "fse_aero.dd_baubar"
       and Path(haken.get("aufbau", "")).name == "aufbau.json"
       and Path(haken.get("werkzeug", "")).resolve() == WURZEL)
pruefe("Bauraum im Projekt: 580 mm lang",
       aufbau["konfiguration"]["bauraum_tiefe_mm"] == 580.0,
       str(aufbau["konfiguration"]["bauraum_tiefe_mm"]))
r2 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "Original",
                     "--bewertung", "panel", "--ohne-baubarkeit", "--projekte", str(arbeit / "p2")],
                    capture_output=True, text=True)
pruefe("--ohne-baubarkeit: ausgeschaltet (wie Phis Original)",
       r2.returncode == 0 and json.loads((arbeit / "p2" / "Original" / "config.json").read_text(
           encoding="utf-8"))["optimizer"]["dd_baubarkeit"]["enabled"] is False)

r4 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "Slat",
                     "--bewertung", "panel", "--elemente", "4", "--slats", "1",
                     "--projekte", str(arbeit / "p4")], capture_output=True, text=True)
slat_cfg = json.loads((arbeit / "p4" / "Slat" / "config.json").read_text(encoding="utf-8")) \
    if r4.returncode == 0 else {"parameters": []}
slat_auf = json.loads((arbeit / "p4" / "Slat" / "aufbau.json").read_text(encoding="utf-8")) \
    if r4.returncode == 0 else {}
slat_namen = [p["name"] for p in slat_cfg["parameters"]]
pruefe("--elemente 4 --slats 1: Slat vor dem Main, Main ist Element 2, 66 freie Parameter",
       r4.returncode == 0 and slat_auf.get("hauptelement") == 1
       and len(slat_namen) == 66 and any("Slat" in n and "Overlap" in n for n in slat_namen)
       and any("Slat" in n and "Mode01" in n for n in slat_namen),
       f"{len(slat_namen)} Parameter, {slat_auf.get('namen_elemente')} {(r4.stderr or '')[-200:]}")

print("\n-- Mindestsehne (19.11.2026: Flap mit 25 mm liess sich nicht vernetzen)")
from fse_aero import wing, werkstatt as ws, schleife as sl  # noqa: E402
pruefe("Mindestsehne 60 mm", wing.MIN_SEHNE_MM == 60.0)

print("\n-- Aufraeumen des Variantenordners (19.11.2026)")
probe = arbeit / "aufraeumen"
probe.mkdir()
for n in ("Parameter.txt", "Postprocessing.txt", "AOA_results.csv", "ERGEBNIS.txt",
          "Simulation_Completed.flag", "CAD_Updated.flag", "verlauf_cl_AOA_01.csv", "verlauf_cd.csv",
          "profil_1.txt", "profil_2.txt", "sweep.csv", "abgleich.json", "abgleich.txt", "erbgut.json",
          "gen_01_kandidat_02.txt", "geometrie.step", "star.log", "werkstatt.log", "netz_nase.png",
          "residuen.csv"):
    (probe / n).write_text("x", encoding="utf-8")
verschoben = ws.aufraeumen(probe)
oben = sorted(p.name for p in probe.iterdir() if p.is_file())
pruefe("oben bleiben nur Parameter, Postprocessing, AOA_results, ERGEBNIS und die Flags",
       oben == sorted(["Parameter.txt", "Postprocessing.txt", "AOA_results.csv", "ERGEBNIS.txt",
                       "Simulation_Completed.flag", "CAD_Updated.flag"]), ", ".join(oben))
pruefe("der Rest liegt in Daten/ (auch residuen.csv, V23), Protokolle/ und Bilder/Netzdetails/",
       verschoben == 14 and (probe / "Daten" / "geometrie.step").exists()
       and (probe / "Daten" / "residuen.csv").exists()
       and (probe / "Protokolle" / "star.log").exists()
       and (probe / "Bilder" / "Netzdetails" / "netz_nase.png").exists(), str(verschoben))

print("\n-- Baubarkeit: Start nur baubar, Kinder reparieren")
import numpy as np  # noqa: E402
from fse_aero import dd_baubar, optimize  # noqa: E402

b = dd_baubar.Baubarkeit(projekte / "Probe" / "aufbau.json", namen)
rng = np.random.default_rng(5)
vorschlag = rng.uniform(b.f_unten, b.f_oben, (8, len(namen)))
vorschlag[0] = [p["start_value"] for p in cfgj["parameters"]]
roh = sum(b.pruefen(x) == 0.0 for x in vorschlag)
start, info = b.startpopulation(vorschlag, rng)
# V13 (24.11.2026): Plaetze 2..1+L sind Literatur-Startentwuerfe, die uebrigen
# werden wie bisher nur neu gezogen, wenn sie nicht baubar sind
lit = info.get("literatur", 0)
roh_rest = sum(b.pruefen(x) == 0.0 for i, x in enumerate(vorschlag) if not 1 <= i <= lit)
pruefe("Anfangspopulation: alle 8 baubar, Startdesign bleibt",
       all(b.pruefen(x) == 0.0 for x in start) and np.allclose(start[0], vorschlag[0])
       and info["neu_gezogen"] == (8 - lit) - roh_rest,
       f"vorher {roh} von 8 baubar, {lit} Literatur-Startentwuerfe")
n, g = b.dna.n_modes, optimize.GENE_JE_ELEMENT
sehne = b.i_haupt_sehne
lang = b.genom(start[0]).copy()
lang[sehne] *= 1.25                                   # zu lang machen
x_lang = b.zahlen(lang)
x_rep, bericht = b.reparieren(x_lang, rng)
g_rep = b.genom(x_rep)
pruefe("zu langer Fluegel: Sehnen gekuerzt, baubar, Formen/Winkel/Flap-% unveraendert",
       bericht.art == "repariert" and b.pruefen(x_rep) == 0.0
       and g_rep[sehne] < lang[sehne]
       and all(np.allclose(g_rep[e * g:e * g + n + 1], lang[e * g:e * g + n + 1])
               for e in range(b.lk.elemente))
       and all(np.isclose(g_rep[e * g + n + 1], lang[e * g + n + 1])
               for e in range(b.lk.elemente) if e != b.main)
       and all(np.isclose(g_rep[e * g + n + 2], lang[e * g + n + 2])
               for e in range(b.lk.elemente)),
       f"{bericht.art}: {' | '.join(bericht.schritte)}")
from pymoo.core.population import Population  # noqa: E402
from pymoo.core.problem import Problem  # noqa: E402
from pymoo.operators.crossover.sbx import SBX  # noqa: E402
from pymoo.operators.mutation.pm import PM  # noqa: E402
problem = Problem(n_var=len(namen), xl=b.f_unten, xu=b.f_oben)
eltern = Population.new(X=start)
arten = {}
kinder_ok = True
for _ in range(5):
    paare = np.array([rng.choice(len(start), 2, replace=False) for _ in range(2)])
    kinder = PM(prob=1.0, eta=20).do(problem, SBX(prob=0.9, eta=15).do(
        problem, eltern, parents=paare, random_state=rng), random_state=rng)
    for x in kinder.get("X"):
        y, bericht = b.reparieren(x, rng)
        arten[bericht.art] = arten.get(bericht.art, 0) + 1
        kinder_ok &= b.pruefen(y) == 0.0
pruefe("20 Kinder (SBX + PM wie im Framework): danach alle baubar", kinder_ok, str(arten))
pruefe("davon hoechstens jedes vierte neu gezogen (sonst baubar oder repariert)",
       arten.get("neu_gezogen", 0) + arten.get("aufgegeben", 0) <= 5, str(arten))

print("\n-- Ein ganzer kleiner Lauf (Panelverfahren statt Star-CCM+)")
try:
    import pymoo  # noqa: F401
    pymoo_da = True
except ImportError:
    pymoo_da = False
if not pymoo_da:
    print("Uebersprungen - pymoo fehlt (pip install -r requirements.txt)")
else:
    # wie im AeroTool: Startgeneration vorher festlegen (19.11.2026)
    _sgp = dd_lauf.Startgeneration(projekte / "Probe")
    _sgp.erzeugen()
    _sgp.speichern()
    fw = arbeit / "dd_framework"
    shutil.copytree(WURZEL / "dd_framework" / "01_Framework", fw / "01_Framework",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(projekte, fw / "02_Projekte")
    r = subprocess.run([sys.executable, "01_Framework/main.py", "--config",
                        "02_Projekte/Probe/config.json"], cwd=fw, capture_output=True,
                       text=True, timeout=1200)
    pruefe("Phis main.py laeuft durch", r.returncode == 0, (r.stdout + r.stderr)[-300:])
    lauf = next((fw / "02_Projekte" / "Probe").glob("*_Optimization"), None)
    zeilen = list(csv.DictReader(open(lauf / "03_Ergebnisse" / "evaluations.csv",
                                      encoding="utf-8-sig"), delimiter=";")) if lauf else []
    pruefe("6 Kandidaten bewertet, keiner 'failed'",
           len(zeilen) == 6 and all(z["status"] == "completed" for z in zeilen))
    pruefe("alle Kandidaten baubar (Geometrie = 0), auch die Kinder",
           zeilen and all(float(z["constraint_Baubar_value"]) == 0.0 for z in zeilen),
           ", ".join(z["constraint_Baubar_value"] for z in zeilen))
    log = (lauf / "03_Ergebnisse" / "Baubarkeit.log") if lauf else None
    pruefe("Baubarkeit.log geschrieben (Anfangspopulation)",
           log is not None and log.exists()
           and "Anfangspopulation" in log.read_text(encoding="utf-8"))
    pruefe("Startgeneration aus dem AeroTool uebernommen (startgeneration.json)",
           log is not None and log.exists()
           and "aus startgeneration.json" in log.read_text(encoding="utf-8"))
    _erste = [z for z in zeilen if z.get("generation") in ("0", "0.0")]
    _wert = _sgp.namen[-1]
    pruefe("erste Generation = die Werte aus der Vorschau",
           len(_erste) == len(_sgp.entwuerfe) and all(
               abs(float(z[_wert]) - float(e.werte[-1])) < 1e-9
               for z, e in zip(_erste, _sgp.entwuerfe)),
           f"{len(_erste)} / {len(_sgp.entwuerfe)}")
    gerechnet = [d for d in (lauf / "02_Prozessdateien" / "01_Varianten").iterdir()
                 if (d / "AOA_results.csv").exists()] if lauf else []
    pruefe("baubare Kandidaten haben AOA_results.csv oben und sweep.csv in Daten/",
           gerechnet and all((d / "Daten" / "sweep.csv").exists() for d in gerechnet),
           f"{len(gerechnet)} gerechnet")
    pruefe("Variantenordner aufgeraeumt: oben hoechstens 6 Dateien, werkstatt.log in Protokolle/",
           gerechnet and all(len([f for f in d.iterdir() if f.is_file()]) <= 6
                             and (d / "Protokolle" / "werkstatt.log").exists() for d in gerechnet),
           "; ".join(f"{d.name}: {len([f for f in d.iterdir() if f.is_file()])}" for d in gerechnet[:3]))
    # Stammbaum (21.11.2026): Eltern je Kind, daraus die Vielfalt-Anzeige
    _sb = (lauf / "03_Ergebnisse" / "stammbaum.csv") if lauf else None
    _sbz = list(csv.DictReader(open(_sb, encoding="utf-8-sig"), delimiter=";")) if _sb and _sb.exists() else []
    _ids = {z["candidate_id"]: int(float(z["generation"])) for z in zeilen}
    _kinder = [z for z in _sbz if int(float(z["generation"])) > 0]
    pruefe("stammbaum.csv: Startentwuerfe ohne Eltern, jedes Kind mit 1-2 Eltern aus frueheren Generationen",
           _sbz and all(not z["eltern"] for z in _sbz if int(float(z["generation"])) == 0) and _kinder
           and all(1 <= len(z["eltern"].split("+")) <= 2
                   and all(_ids.get(e, 99) < int(float(z["generation"])) for e in z["eltern"].split("+"))
                   for z in _kinder),
           "; ".join(f"{z['candidate_id']}<-{z['eltern']}" for z in _sbz[-3:]))
    from fse_aero import vielfalt as _vf
    _v = _vf.lesen(lauf) if lauf else None
    _k = _vf.kennzahlen(_v) if _v else []
    pruefe("Vielfalt: echter Stammbaum erkannt, Anteile je Generation summieren zu 100 %",
           _v is not None and _v.echter_stammbaum and _k
           and all(abs(float(z["anteile"].sum()) - 1.0) < 1e-9 for z in _k),
           _vf.zusammenfassung(_v) if _v else "-")
    # Zentrale Ergebnistabelle (22.11.2026)
    from fse_aero import sammeltabelle as _st
    _ziel = Path(tempfile.mkdtemp(prefix="fse_tabelle_"))
    _r = _st.erstellen([lauf.parent.parent], _ziel, melden=lambda _t: None) if lauf else {}
    _tz = list(csv.DictReader(open(_ziel / _st.DATEI_VARIANTEN, encoding="utf-8-sig"), delimiter=";")) \
        if (_ziel / _st.DATEI_VARIANTEN).exists() else []
    _kind = next((z for z in _tz if z.get("generation") == "1"), {})
    pruefe("Ergebnistabelle: je Variante eine Zeile mit Eltern, Status, Genen und Werten je Winkel",
           len(_tz) == len(zeilen) and _kind.get("eltern") and any(k.startswith("E1_") for k in _tz[0])
           and any(k.startswith("cl@") for k in _tz[0]) and all(z["status"] in ("ok", "fehler") for z in _tz),
           f"{len(_tz)} Zeilen, {len(_tz[0]) if _tz else 0} Spalten")
    pruefe("Ergebnistabelle: Lauf-Uebersicht und Excel mit Erklaerung",
           (_ziel / _st.DATEI_LAEUFE).exists() and (not _r.get("excel") or (_ziel / _st.DATEI_EXCEL).exists()),
           str(_r))
    # Statistische Auswertung (22.11.2026)
    from fse_aero import statistik as _sk
    import numpy as _np
    _sz = Path(tempfile.mkdtemp(prefix="fse_statistik_"))
    try:
        _sr = _sk.auswerten([lauf], _sz, melden=lambda _t: None) if lauf else {"laeufe": 0}
    except Exception as _f:                  # noqa: BLE001
        _sr = {"laeufe": 0, "fehler": str(_f)}
    _skz = (_sr.get("kennzahlen") or [{}])[0]
    _bilder = sorted(p.name for p in _sz.glob("*.png"))
    pruefe("Statistik: Bericht (html, md, json) und Bilder Verlauf/Pareto/Einfluss/Konvergenz/Abloesung",
           _sr.get("laeufe") == 1 and (_sz / "Statistik.html").exists() and (_sz / "kennzahlen.json").exists()
           and all(any(b.endswith(f"_{a}.png") for b in _bilder)
                   for a in ("verlauf", "pareto", "einfluss", "konvergenz", "abloesung")),
           f"{_sr} {_bilder}")
    pruefe("Statistik: Generationen vollstaendig, bester bisher steigt nie ab",
           len(_skz.get("je_generation", [])) == len({z["generation"] for z in zeilen})
           and all(b["bester_bisher"] is None or a["bester_bisher"] is None or b["bester_bisher"] >= a["bester_bisher"]
                   for a, b in zip(_skz.get("je_generation", []), _skz.get("je_generation", [])[1:])),
           str(_skz.get("je_generation")))
    _m = _sk.pareto_maske(_np.array([1.0, 2.0, 2.0, 1.5]), _np.array([0.1, 0.2, 0.3, 0.25]))
    _e = _sk.einfluss(_sk.laden(lauf), "cl_nutzbar") if lauf else []
    pruefe("Statistik: Pareto-Front richtig, korrigiertes q nie kleiner als p",
           list(_m) == [True, True, False, False] and all(e["q"] >= e["p"] - 1e-12 for e in _e),
           f"{list(_m)}, {len(_e)} Gene")
    pruefe("Geometrie-Wert nie negativ, kein Flag-Fehler",
           all(float(z["constraint_Baubar_value"]) >= 0 for z in zeilen))

    print("\n-- Hoehenvergleich der besten Kandidaten (19.11.2026)")
    r5 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_hoehen.py"),
                         "--aufbau", str(fw / "02_Projekte" / "Probe" / "aufbau.json"),
                         "--lauf", str(lauf), "--hoehen", "30,50", "--anzahl", "2",
                         "--bewertung", "panel"], capture_output=True, text=True, timeout=600)
    hv = lauf / "04_Hoehenvergleich" if lauf else None
    hz = list(csv.DictReader(open(hv / "Hoehenvergleich.csv", encoding="utf-8-sig"),
                             delimiter=";")) if hv and (hv / "Hoehenvergleich.csv").exists() else []
    pruefe("dd_hoehen.py laeuft, 2 Kandidaten x 2 Hoehen + Laufwerte = 6 Zeilen",
           r5.returncode == 0 and len(hz) == 6, (r5.stdout + r5.stderr)[-300:])
    nach = [z for z in hz if z["Quelle"] == "Nachrechnung"]
    pruefe("alle Nachrechnungen ok mit C_L und C_D",
           nach and all(z["Status"] == "ok" and z["C_L"] and z["C_D"] for z in nach),
           "; ".join(f"{z['Kandidat']} {z['tiefster_Punkt_mm']}: {z['Status']}" for z in nach))
    uebers = [next(iter(sorted((d / "Daten").glob("gen_*_kandidat_*.txt"))), None)
              for d in sorted(hv.glob("*_tief030mm"))] if hv else []
    pruefe("Uebergabe der 30-mm-Ordner nennt bodenabstand_mm = 30",
           uebers and all(u is not None and "bodenabstand_mm = 30.0000" in u.read_text(encoding="utf-8")
                          for u in uebers))
    def _nase(ordner):
        u = next(iter(sorted((ordner / "Daten").glob("gen_*_kandidat_*.txt"))), None)
        m = re.search(r"^nase_ueber_strasse_mm\s*=\s*([-+0-9.eE]+)",
                      u.read_text(encoding="utf-8"), re.M) if u else None
        return float(m.group(1)) if m else None
    paare = [(_nase(d), _nase(d.with_name(d.name.replace("tief030mm", "tief050mm"))))
             for d in sorted(hv.glob("*_tief030mm"))] if hv else []
    # Das Panelverfahren rechnet ohne Boden; was Star-CCM+ bekommt, steht in
    # der Uebersicht: die Nase muss 20 mm hoeher sitzen.
    pruefe("Nase fuer Star-CCM+ bei 50 mm genau 20 mm hoeher als bei 30 mm",
           paare and all(n30 is not None and n50 is not None and abs(n50 - n30 - 20.0) < 1e-3
                         for n30, n50 in paare), str(paare))
    r6 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_hoehen.py"),
                         "--aufbau", str(fw / "02_Projekte" / "Probe" / "aufbau.json"),
                         "--lauf", str(lauf), "--hoehen", "30,50", "--anzahl", "2",
                         "--bewertung", "panel"], capture_output=True, text=True, timeout=600)
    pruefe("zweiter Start ueberspringt fertige Ordner",
           r6.returncode == 0 and "4 Ordner schon fertig" in r6.stdout, r6.stdout[-200:])
    # V5 (23.11.2026): Matrix Hoehe x Winkel, Bremsfall, Kurven
    mz = list(csv.DictReader(open(hv / "Hoehen_Winkel_Matrix.csv", encoding="utf-8-sig"),
                             delimiter=";")) if hv and (hv / "Hoehen_Winkel_Matrix.csv").exists() else []
    _w = sorted({float(z["Winkel_grad"]) for z in mz})
    pruefe("V5: Matrix mit dem feinen Sweep -8 ... +2 Grad je Hoehe (2 x 2 x 11 Zeilen)",
           len(mz) == 44 and _w == [float(w) for w in range(-8, 3)], f"{len(mz)} Zeilen, {_w}")
    bz = list(csv.DictReader(open(hv / "Bremsfall.csv", encoding="utf-8-sig"), delimiter=";")) \
        if hv and (hv / "Bremsfall.csv").exists() else []
    pruefe("V5: Bremsfall-Tabelle je Kandidat (45 mm und 40 mm zwischen 30/50 interpoliert, 23c)",
           len(bz) == 2 and all(z["C_L_normal"] != "" and z["C_L_bremsen"] != "" for z in bz),
           str(bz)[:200])
    kz = list(csv.DictReader(open(hv / "Kipppunkt.csv", encoding="utf-8-sig"), delimiter=";")) \
        if hv and (hv / "Kipppunkt.csv").exists() else []
    pruefe("Kipppunkt standardmaessig aus (Marco 23.11. 16:29): keine Kipppunkt.csv",
           hv is not None and not kz, str(kz)[:200])
    # mit --kipppunkt: alles schon gerechnet, nur die Auswertung kommt dazu
    r7 = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_hoehen.py"),
                         "--aufbau", str(fw / "02_Projekte" / "Probe" / "aufbau.json"),
                         "--lauf", str(lauf), "--hoehen", "30,50", "--anzahl", "2",
                         "--bewertung", "panel", "--kipppunkt"], capture_output=True, text=True, timeout=600)
    kz = list(csv.DictReader(open(hv / "Kipppunkt.csv", encoding="utf-8-sig"), delimiter=";")) \
        if hv and (hv / "Kipppunkt.csv").exists() else []
    pruefe("--kipppunkt: Kipppunkt-Tabelle je Kandidat (bei nur 2 Hoehen: Hinweis)",
           r7.returncode == 0 and len(kz) == 2 and all(z["Hinweis"] for z in kz), str(kz)[:200])
    pruefe("V5: Kurve je Kandidat als Bild",
           hv is not None and len(list(hv.glob("Kurve_*.png"))) == 2)

print("\n-- Lizenzen und Kerne (19.11.2026 abends)")
from fse_aero import dd_lauf as _dl2, starccm as _st  # noqa: E402
os.environ["FSE_LIZENZDATEI"] = str(arbeit / "lizenz" / "lizenz_podkey.txt")
pruefe("ohne Datei: keine Lizenz, 0 Plaetze", not _dl2.lizenz_vorhanden() and _dl2.lizenz_plaetze() == 0)
_dl2.lizenzen_speichern([("AAAA-BBBB-CCCC-1111", 1), (" EEEE-FFFF-2222 ", 2)])
_txt = (arbeit / "lizenz" / "lizenz_podkey.txt").read_text(encoding="utf-8")
_erste = next(z for z in _txt.splitlines() if z.strip() and not z.startswith("#")).split()[0]
pruefe("Speichern/Lesen: 2 Schluessel, 3 Plaetze; erste Nicht-#-Zeile beginnt mit dem Schluessel "
       "(_lizenz.bat liest so)", _dl2.lizenzen() == [("AAAA-BBBB-CCCC-1111", 1), ("EEEE-FFFF-2222", 2)]
       and _dl2.lizenz_plaetze() == 3 and _erste == "AAAA-BBBB-CCCC-1111")
pruefe("Anzeige nur mit den letzten 4 Zeichen", _dl2.verdeckt("AAAA-BBBB-CCCC-1111").endswith("1111")
       and "AAAA" not in _dl2.verdeckt("AAAA-BBBB-CCCC-1111"))
pruefe("Verteilung: 4 Kerne/1 Platz -> 1x4, 8/3 -> 3x2, 192/6 -> 6x32, 3/2 -> 1x3",
       [_dl2.verteilung(4, 1), _dl2.verteilung(8, 3), _dl2.verteilung(192, 6), _dl2.verteilung(3, 2)]
       == [(1, 4), (3, 2), (6, 32), (1, 3)])
_pp = arbeit / "pp"
_pp.mkdir()
(_pp / "config.json").write_text(json.dumps({"simulation": {"max_parallel_simulations": 1}}),
                                 encoding="utf-8")
_dl2.parallel_setzen(_pp, 3)
pruefe("parallel_setzen schreibt max_parallel_simulations", json.loads(
    (_pp / "config.json").read_text(encoding="utf-8"))["simulation"]["max_parallel_simulations"] == 3)
(_pp / "konsole.log").write_bytes("Parameterdateien f\u00fcr die Anfangspopulation".encode("cp1252"))
pruefe("konsole.log in cp1252 wird richtig gelesen (fuer statt f?r)",
       "für" in _dl2._lesen(_pp / "konsole.log"))
_e = _st.StarEinstellungen(lizenz_datei=os.environ["FSE_LIZENZDATEI"])
_a = _st._platz_nehmen(_e, warte_s=0.01)
_b = _st._platz_nehmen(_e, warte_s=0.01)
_c = _st._platz_nehmen(_e, warte_s=0.01)
_voll = _st._platz_nehmen(_e, abbrechen=lambda: True, warte_s=0.01)
pruefe("Lizenzplaetze: 3 Plaetze vergeben (Schluessel 1, 2, 2), der vierte wartet",
       [x[1] for x in (_a, _b, _c)] == [1, 2, 2] and _voll == _st.ANGEHALTEN)
_st._freigeben(_b[0])
_d = _st._platz_nehmen(_e, warte_s=0.01)
pruefe("freigegebener Platz wird wieder vergeben", _d not in (None, _st.ANGEHALTEN) and _d[1] == 2)
for _x in (_a, _c, _d):
    _st._freigeben(_x[0])
_sperr = (arbeit / "lizenz" / "lizenz_plaetze")
pruefe("in den Sperrdateien steht kein Schluessel",
       all("AAAA" not in f.read_text(errors="ignore") and "EEEE" not in f.read_text(errors="ignore")
           for f in _sperr.glob("*.lock")))
_skript = arbeit / "sperre_prozess.py"
_skript.write_text(
    "import sys, time\nsys.path.insert(0, sys.argv[1])\nfrom fse_aero import starccm\n"
    "e = starccm.StarEinstellungen(lizenz_datei=sys.argv[2])\n"
    "p = starccm._platz_nehmen(e, warte_s=0.05)\nprint(p[1], flush=True)\ntime.sleep(1.5)\n",
    encoding="utf-8")
_t0 = time.time()
_procs = [subprocess.Popen([sys.executable, str(_skript), str(WURZEL), os.environ["FSE_LIZENZDATEI"]],
                           stdout=subprocess.PIPE, text=True) for _ in range(4)]
_aus = [pr.communicate(timeout=60)[0].strip() for pr in _procs]
_dauer = time.time() - _t0
pruefe("4 Prozesse, 3 Plaetze: einer wartet auf den ersten freien (ueber Prozessgrenzen)",
       sorted(_aus) == ["1", "1", "2", "2"] and _dauer > 2.5, f"{_aus} {_dauer:.1f} s")
del os.environ["FSE_LIZENZDATEI"]

print("\n-- Lauffenster erkennen (tasklist, deutsches Windows)")
import types  # noqa: E402
_os_alt, _run_alt = _dl2.os, _dl2.subprocess.run
_dl2.os = types.SimpleNamespace(name="nt", environ=os.environ)
try:
    _dl2.subprocess.run = lambda *a, **k: types.SimpleNamespace(
        stdout="INFORMATION: Es werden keine Aufgaben mit den angegebenen Kriterien ausgeführt.\r\n"
               .encode("cp850"), stderr=b"")
    _ohne = _dl2.laeuft("Probe")
    _dl2.subprocess.run = lambda *a, **k: types.SimpleNamespace(
        stdout=b"cmd.exe   4711 Console  1  3.000 K Running  WS0X  0:00:01 DD-Lauf Probe\r\n", stderr=b"")
    _mit = _dl2.laeuft("Probe")
finally:
    _dl2.os, _dl2.subprocess.run = _os_alt, _run_alt
pruefe("tasklist ohne Treffer (Umlaut in cp850) -> False statt Absturz; mit Treffer -> True",
       _ohne is False and _mit is True, f"{_ohne} {_mit}")

shutil.rmtree(arbeit, ignore_errors=True)
print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
if not pymoo_da:
    print("Uebersprungen - pymoo fehlt")
sys.exit(0 if all(ergebnisse) else 1)
