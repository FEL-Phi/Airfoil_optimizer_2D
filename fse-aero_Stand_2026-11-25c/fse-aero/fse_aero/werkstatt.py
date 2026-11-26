"""
Die Werkstatt fuer Phis Optimierer (DD-Framework, seit 17.11.2026).

Phis Felsaris-Framework (in fse-aero als dd_framework/ mitgeliefert) denkt
sich die Fluegel aus - es kennt nur Zahlen. Diese Datei macht aus den Zahlen
eines Kandidaten ein Ergebnis:

    Parameter.txt  ->  Fluegel bauen und pruefen  ->  STEP  ->  Star-CCM+
    (alle Winkel in EINER Rechnung)  ->  Winkelwahl nach Phi (winkel.py)
    ->  AOA_results.csv, Postprocessing.txt  ->  Simulation_Completed.flag

Aufgerufen wird sie von tools/dd_kandidat.py, und zwar von Phis
process_manager als "simulation.command" - je Kandidat einmal, im
Variantenordner. Was sie braucht, steht in aufbau.json neben der
config.json des Projekts (geschrieben von tools/dd_projekt_anlegen.py):
die Laufkonfiguration, die Namen der Gene und das Startdesign fuer die
Gene, die nicht optimiert werden (z. B. Overlap des Hauptelements).

Vertrag mit Phis Framework (siehe dd_framework/AGENTS.md):
  - Postprocessing.txt enthaelt GENAU die Zielfunktionen (hier C_D) und
    die unter evaluation.additional_values eingetragenen Zusatzwerte
    (C_L mit Phis Vorzeichen: Abtrieb negativ). Erst temporaer schreiben,
    dann umbenennen.
  - Simulation_Completed.flag erst ganz am Ende, nur bei Erfolg.
  - Bei jedem Fehler: kein Flag, Grund in FEHLER.txt, Rueckgabecode 1 -
    der process_manager markiert den Kandidaten dann als failed.

Bewertung "panel" (nur zum Testen der Kette ohne Lizenz): Abtrieb aus dem
reibungsfreien Panelverfahren, der "Widerstand" ist ein ERSATZWERT
(0,02 + 0,01 * Abtrieb^2), damit die Winkelwahl etwas zu waehlen hat. Damit
wird nichts entschieden.
"""

from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import fields
from datetime import datetime
from pathlib import Path

import numpy as np

from . import config as config_modul
from . import optimize, parametrization, schleife, solidworks, starccm, treiber, wing

AUFBAUDATEI = "aufbau.json"
POSTPROCESSING = "Postprocessing.txt"
FEHLERDATEI = "FEHLER.txt"
BEWERTUNGEN = ("starccm", "panel")


# ----------------------------------------------------------------------
# Namen der Gene (fuer config.json und Parameter.txt)
# ----------------------------------------------------------------------

def _slug(text: str) -> str:
    ersetzt = (text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
               .replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue").replace("ß", "ss"))
    return re.sub(r"[^A-Za-z0-9]+", "_", ersetzt).strip("_")


def gen_namen(erbgut: optimize.Erbgut) -> list[str]:
    """Ein lesbarer, eindeutiger Name je Gen, z. B. E1_Hauptelement_Sehnenlaenge_mm."""
    namen = []
    for i in range(erbgut.laenge):
        element, groesse, einheit = optimize.gen_bezeichnung(erbgut, i)
        nummer = i // optimize.GENE_JE_ELEMENT + 1
        platz = i % optimize.GENE_JE_ELEMENT
        if platz < erbgut.dna.n_modes:          # PCA-Mode: Nummer davor (Feinform x7)
            groesse = f"Mode{platz + 1:02d} {groesse}"
        teile = [f"E{nummer}", _slug(element), _slug(groesse)]
        if einheit in ("mm", "Grad", "%"):
            teile.append({"mm": "mm", "Grad": "grad", "%": "prozent"}[einheit])
        namen.append("_".join(t for t in teile if t))
    if len(set(namen)) != len(namen):
        raise RuntimeError("Gen-Namen sind nicht eindeutig")
    return namen


# ----------------------------------------------------------------------
# Projekt anlegen: aufbau.json + config.json fuer Phis Framework
# ----------------------------------------------------------------------

def projekt_anlegen(projektordner: Path, lk: schleife.Laufkonfiguration, dna_pfad: Path,
                    dna: parametrization.ProfileDNA, *, ziel_cl: float,
                    bewertung: str, python: str, kandidat_skript: Path,
                    fse_config: Path | None, population: int, kinder: int,
                    generationen: int, seed: int, sim_timeout_s: int,
                    parallel: int = 1, baubarkeit: bool = True,
                    main_winkel_frei: bool = True, gurney_max_prozent: float = 0.0,
                    pareto: bool = False, pareto_untergrenze: float = 0.0) -> dict:
    """Schreibt aufbau.json und config.json in den Projektordner.

    project.name = Ordnername (Pflicht in Phis Framework). Rueckgabe: die config.

    main_winkel_frei (seit 18.11.2026, Entscheidung Marco): Der Anstellwinkel
    des Hauptelements ist ein freier Parameter. Er legt die Grundlage des
    Fluegels fest und gilt intern als 0 Grad; der Sweep dreht den ganzen
    Fluegel um diese Lage (-2/0/+2 Grad relativ). So arbeitet auch der eigene
    GA. Mit False wie bis 17.11. (Phi, 14.11.): Main fest auf 0 Grad.

    baubarkeit (seit 18.11.2026): optimizer.dd_baubarkeit eintragen - die
    Anfangspopulation besteht dann nur aus baubaren Entwuerfen, Kinder werden
    repariert (fse_aero/dd_baubar.py, Entscheidung Marco).

    gurney_max_prozent (V8, seit 23.11.2026): > 0 gibt einen zusaetzlichen
    Parameter Gurney_Prozent (0 bis dieser Wert, in % der Sehne des letzten
    Elements). Er gehoert nicht zum Erbgut der Elemente ("Zusatzgen",
    aufbau.json "zusatzgene"); die Werkstatt baut die Leiste daraus.

    pareto (V3, Entscheidung Marco 23.11.2026: "Pareto ohne Latte"): zwei
    Ziele - C_D klein und C_L klein (= Abtrieb gross, Phis Vorzeichen) - mit
    NSGA-II. Harte Bedingungen nur Baubar (Geometrie <= 0) und Nutzbar
    (ein ruhiger Winkel mit Abstand zur Abloesung, Wert "Unnutzbar" <= 0).
    pareto_untergrenze > 0 (Schalter, sonst aus): zusaetzlich C_L <= -Wert.
    lk.sweep_wahl muss dann "pareto" sein.
    """
    if bewertung not in BEWERTUNGEN:
        raise ValueError(f"Bewertung {bewertung!r} unbekannt ({', '.join(BEWERTUNGEN)})")
    probleme = lk.bauraum_probleme() + lk.sweep_probleme()
    if pareto and lk.sweep_wahl != "pareto":
        probleme.append("Pareto-Lauf: die Laufkonfiguration braucht sweep_wahl = pareto.")
    if pareto and not lk.sweep_liste():
        probleme.append("Pareto-Lauf braucht einen Winkel-Sweep.")
    if probleme:
        raise ValueError("\n".join(probleme))
    projektordner.mkdir(parents=True, exist_ok=True)

    saat, main_index = wing.default_wing(dna, count=lk.elemente, space=lk.bauraum(),
                                         inverted=lk.abtriebsrichtung, slats=lk.slats)
    for element in saat:
        element.height_mm = 0.0
    namen_elemente = [e.name for e in saat]
    erbgut = optimize.Erbgut(dna=dna, space=lk.bauraum(), anzahl=lk.elemente,
                             main_index=main_index, grenzen=lk.grenzen(),
                             inverted=lk.abtriebsrichtung, namen=tuple(namen_elemente))
    start = erbgut.von_elementen(saat)
    unten, oben = erbgut.bereiche()
    start = np.clip(start, unten, oben)
    start = _start_strecken(dna, start, erbgut, lk, unten, oben, main_index)
    namen = gen_namen(erbgut)
    if lk.sweep_liste() and not main_winkel_frei:
        # Bis 17.11. (Phi, 14.11.): Das Main liegt im CAD bei 0 Grad, Star
        # dreht den ganzen Fluegel - Main-Winkel fest auf 0. Seit 18.11. ist
        # er frei (siehe Docstring): Die Grundlage des Fluegels darf sich
        # aendern, und die Winkelreihe liegt jeweils um diese Grundlage.
        i = main_index * optimize.GENE_JE_ELEMENT + dna.n_modes + 2
        start[i] = unten[i] = oben[i] = 0.0

    parameter = []
    for name, s, u, o in zip(namen, start, unten, oben):
        if o - u > 1e-12:            # feste Gene (u == o) optimiert Phis Framework nicht
            parameter.append({"name": name, "start_value": float(s),
                              "minimum": float(u), "maximum": float(o)})
    zusatzgene = []
    if gurney_max_prozent and float(gurney_max_prozent) > 0.0:
        zusatzgene.append({"name": GURNEY_GEN, "start_value": 0.0, "minimum": 0.0,
                           "maximum": float(gurney_max_prozent)})
    parameter += zusatzgene

    aufbau = {
        "programm": "fse-aero Werkstatt fuer das DD-Framework",
        "angelegt": datetime.now().isoformat(timespec="seconds"),
        "konfiguration": {f.name: getattr(lk, f.name) for f in fields(lk)},
        "hauptelement": main_index,
        "namen_elemente": namen_elemente,
        "gen_namen": namen,
        "startdesign": [float(v) for v in start],
        "dna": str(dna_pfad),
        "fse_config": str(fse_config) if fse_config else "",
        "bewertung": bewertung,
        "ziel_cl": float(ziel_cl),
        "optimierung": "pareto" if pareto else "ziel",
        "pareto_untergrenze": float(pareto_untergrenze) if pareto else 0.0,
        "zusatzgene": zusatzgene,
        "gurney": ({"max_prozent": float(gurney_max_prozent),
                    "min_prozent": wing.GURNEY_MIN_PROZENT, "min_mm": wing.GURNEY_MIN_MM,
                    "dicke_mm": wing.GURNEY_DICKE_MM, "element": "letztes"}
                   if zusatzgene else None),
    }
    (projektordner / AUFBAUDATEI).write_text(
        json.dumps(aufbau, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    befehl = [python, str(kandidat_skript), "--aufbau", str(projektordner / AUFBAUDATEI),
              "{variant_directory}", "{parameter_file}", "{indicator_file}"]
    baubar_bedingung = {
        "name": "Baubar",
        "description": "Geometrie-Verstoss (Bauraum, Mindestspalt, Schlitz verengt "
                       "sich) - 0 = baubar; nicht baubare Entwuerfe werden nicht "
                       "gerechnet.",
        "type": "hard", "source": "postprocessing", "value_name": "Geometrie",
        "operator": "<=", "limit": 0.0, "tolerance": 0.0,
        "violation_scale": 1.0}
    if pareto:
        ziele = [{"name": "C_D", "direction": "minimize", "weight": 1.0},
                 {"name": "C_L", "direction": "minimize", "weight": 1.0}]
        bedingungen = [baubar_bedingung, {
            "name": "Nutzbar",
            "description": "Mindestens ein nutzbarer Winkel (ruhig oder gleichmaessig "
                           "periodisch, 1,5 Grad Abstand zur Abloesung) - 0 = ja, 1 = nein.",
            "type": "hard", "source": "postprocessing", "value_name": "Unnutzbar",
            "operator": "<=", "limit": 0.0, "tolerance": 0.0, "violation_scale": 1.0}]
        if pareto_untergrenze and float(pareto_untergrenze) > 0.0:
            bedingungen.append({
                "name": "Abtrieb_Untergrenze",
                "description": f"Schalter: C_L <= -{float(pareto_untergrenze):g} (1 m^2 je "
                               "Meter Spannweite).",
                "type": "hard", "source": "postprocessing", "value_name": "C_L",
                "operator": "<=", "limit": -float(pareto_untergrenze), "tolerance": 0.0,
                "violation_scale": float(pareto_untergrenze)})
        zusatzwerte = ["Geometrie", "Unnutzbar", "Winkel_grad", "Rueckstroemung",
                       "Abtrieb_bei_Winkel"]
    else:
        ziele = [{"name": "C_D", "direction": "minimize", "weight": 1.0}]
        bedingungen = [{
            "name": "Abtrieb",
            "description": f"C_L <= -{ziel_cl:g} (Phi: Abtrieb negativ). C_L ist der "
                           "nutzbare Abtrieb ueber alle Winkel (1,5 Grad Abstand zur "
                           "Abloesung, unruhige Winkel zaehlen nicht).",
            "type": "hard", "source": "postprocessing", "value_name": "C_L",
            "operator": "<=", "limit": -float(ziel_cl), "tolerance": 0.0,
            "violation_scale": float(ziel_cl)}, baubar_bedingung]
        zusatzwerte = ["C_L", "Geometrie", "Winkel_grad", "Rueckstroemung",
                       "Abtrieb_bei_Winkel"]
    config = {
        "project": {"name": projektordner.name},
        "run": {"type": "Optimization"},
        "initialization": {"framework_source_directory": "../../01_Framework/framework_files"},
        "parameters": parameter,
        "objectives": ziele,
        "constraints": {"enabled": True, "items": bedingungen},
        "cad_update": {"mode": "test_model", "indicator_file": "CAD_Updated.flag",
                       "polling_interval_seconds": 1, "timeout_seconds": 60,
                       "_info": "Geometrie baut die Werkstatt im simulation-Schritt."},
        "simulation": {"mode": "external", "command": befehl,
                       "indicator_file": "Simulation_Completed.flag",
                       "polling_interval_seconds": 5 if bewertung == "starccm" else 1,
                       "timeout_seconds": int(sim_timeout_s),
                       "max_parallel_simulations": int(parallel),
                       "wait_for_process_exit": True},
        "evaluation": {"mode": "external", "polling_interval_seconds": 1,
                       "timeout_seconds": 60,
                       "additional_values": zusatzwerte},
        "optimizer": {
            "method": "nsga2" if pareto else "ga", "population_size": int(population),
            "offspring_size": int(kinder), "maximum_generations": int(generationen),
            "maximum_evaluations": int(population + kinder * generationen),
            "stagnation_generations": 0, "stagnation_tolerance": 1e-8,
            "failure_penalty": 1e30, "rng": {"mode": "fixed", "seed": int(seed)},
            "initial_design": {"method": "latin_hypercube", "include_start_design": True},
            "operators": {"crossover_probability": 0.9, "crossover_eta": 15.0,
                          "mutation_probability": "automatic", "mutation_eta": 20.0},
            "dd_baubarkeit": {
                "enabled": bool(baubarkeit),
                "_info": "DD-Erweiterung 18.11.2026: Start nur baubar, Kinder reparieren "
                         "(Sehnen kuerzen, Overlap/Spalt verschieben), sonst neu ziehen.",
                "werkzeug": str(Path(__file__).resolve().parent.parent),
                "modul": "fse_aero.dd_baubar",
                "aufbau": str((projektordner / AUFBAUDATEI).resolve())},
        },
        "doe": {"method": "latin_hypercube", "number_of_samples": int(population),
                "rng": {"mode": "fixed", "seed": int(seed)}, "include_start_design": True},
        "multi_objective": {"preferred_solution": {"enabled": False}},
    }
    (projektordner / "config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return config


# ----------------------------------------------------------------------
# Einen Kandidaten rechnen
# ----------------------------------------------------------------------

class WerkstattFehler(RuntimeError):
    pass


def geometrie_verstoss(dna, genom: np.ndarray, erbgut: optimize.Erbgut,
                       lk: schleife.Laufkonfiguration) -> tuple[float, list[str], list]:
    """Wie weit ein Entwurf von einem baubaren Fluegel weg ist (0 = baubar).

    Dieselben Pruefungen wie der Vorfilter der Schleife, nur als ZAHL statt
    als Ja/Nein: Phis Optimierer bekommt sie als Constraint "Geometrie <= 0"
    und lernt so, wohin er sich bewegen muss - statt dass ein Entwurf
    einfach "failed" ist (failure_penalty sagt dem Optimierer nichts).
    Jeder Anteil ist auf seine Grenze bezogen (0,1 = 10 % daneben).
    Rueckgabe: (Verstoss, Gruende, platzierte Elemente oder [])
    """
    from . import aero
    try:
        elemente = erbgut.zu_elementen(genom)
        platziert = wing.assemble(dna, elemente, lk.abtriebsrichtung, erbgut.main_index)
    except (ValueError, np.linalg.LinAlgError) as fehler:
        return 10.0, [f"Anordnung nicht baubar: {fehler}"], []
    verstoss, gruende = 0.0, []
    # Mindestsehne (19.11.2026): zu kleine Elemente lassen sich nicht vernetzen.
    for e in elemente:
        if float(e.chord_mm) < wing.MIN_SEHNE_MM - 1e-9:
            verstoss += (wing.MIN_SEHNE_MM - float(e.chord_mm)) / wing.MIN_SEHNE_MM
            gruende.append(f"{e.name}: Sehne {float(e.chord_mm):.0f} mm "
                           f"(mindestens {wing.MIN_SEHNE_MM:.0f} mm)")
    if lk.bauraum_pruefen:
        punkte = np.vstack([p.contour for p in platziert])
        space = lk.bauraum()
        laenge, hoehe = float(np.ptp(punkte[:, 0])), float(np.ptp(punkte[:, 1]))
        if laenge > space.depth_mm + 1e-6:
            verstoss += laenge / space.depth_mm - 1.0
            gruende.append(f"{laenge:.0f} mm lang (Bauraum {space.depth_mm:.0f} mm)")
        # V1 (23.11.2026): Mindestlaenge, damit der Fluegel den Bauraum ausnutzt
        min_laenge = float(getattr(lk, "bauraum_min_laenge_mm", 0.0) or 0.0)
        if min_laenge > 0.0 and laenge < min_laenge - 1e-6:
            verstoss += 1.0 - laenge / min_laenge
            gruende.append(f"nur {laenge:.0f} mm lang (mindestens {min_laenge:.0f} mm)")
        if hoehe > space.height_mm + 1e-6:
            verstoss += hoehe / space.height_mm - 1.0
            gruende.append(f"{hoehe:.0f} mm hoch (Bauraum {space.height_mm:.0f} mm)")
    for a, b in zip(platziert, platziert[1:]):
        spalt = wing.slot_gap(a, b)[0]
        if spalt < lk.min_spalt_mm - 1e-6:
            verstoss += (lk.min_spalt_mm - spalt) / lk.min_spalt_mm
            gruende.append(f"Spalt {a.element.name} - {b.element.name} {spalt:.2f} mm")
        if lk.min_verengung > 0.0:
            eintritt, austritt = wing.slot_verengung(a, b)
            if eintritt < lk.min_verengung * austritt:
                verstoss += (lk.min_verengung * austritt - eintritt) / (lk.min_verengung * austritt)
                gruende.append(f"Schlitz {a.element.name} - {b.element.name} verengt sich "
                               f"nicht ({eintritt:.1f} / {austritt:.1f} mm)")
    if verstoss == 0.0:
        try:
            aero.solve(platziert, ground=False, panels_per_side=50)
        except aero.GeometryError as fehler:
            verstoss, gruende = 1.0, [str(fehler)]
        except np.linalg.LinAlgError:
            verstoss, gruende = 1.0, ["Stroemung nicht loesbar - Geometrie entartet"]
    return float(verstoss), gruende, platziert


# V8 (23.11.2026): Name des Zusatzgens fuer den Gurney-Flap
GURNEY_GEN = "Gurney_Prozent"


def gurney_uebersicht(aufbau: dict, zusatz: dict, platziert: list,
                      lk: schleife.Laufkonfiguration) -> list[str]:
    """Die Zeilen fuer die Uebersicht, aus denen kern.py und der Abgleich die
    Gurney-Leiste bauen bzw. nachmessen. Leer ohne Gurney (oder "aus")."""
    g = aufbau.get("gurney") or {}
    if GURNEY_GEN not in zusatz or not g:
        return []
    prozent = float(zusatz[GURNEY_GEN])
    sehne = float(platziert[-1].element.chord_mm)
    # V12: mit Kantenradien 2 mm dick und halbrund (Radius 1 mm, T 2.4.1)
    dicke = wing.GURNEY_DICKE_RUND_MM if getattr(lk, "kantenradien", False) \
        else float(g.get("dicke_mm", wing.GURNEY_DICKE_MM))
    hoehe = wing.gurney_hoehe_mm(prozent, sehne)
    if hoehe <= 0.0:
        return ["", "# Gurney-Flap (V8): aus "
                f"({prozent:.3g} % von {sehne:.0f} mm, gebaut ab {wing.GURNEY_MIN_PROZENT:g} % "
                f"und {wing.GURNEY_MIN_MM:g} mm)", "gurney_hoehe_mm = 0"]
    return ["", f"# Gurney-Flap (V8): {hoehe:.2f} mm hohe Leiste an der Hinterkante des letzten "
                "Elements, senkrecht zur Sehne, auf der Druckseite",
            f"gurney_element = {len(platziert)}",
            f"gurney_prozent = {prozent:.6g}",
            f"gurney_hoehe_mm = {hoehe:.4f}",
            f"gurney_dicke_mm = {dicke:g}",
            f"gurney_seite = {'oben' if lk.abtriebsrichtung else 'unten'}"] + (
        ["gurney_spitze_rund = ja"] if getattr(lk, "kantenradien", False) else [])


def kanten_uebersicht(platziert: list, lk: schleife.Laufkonfiguration) -> list[str]:
    """V12: Zeilen fuer die Uebersicht - runde Hinterkante des letzten Elements
    (baut kern.py) und die gemessenen Radien zur Kontrolle. Leer ohne V12."""
    if not getattr(lk, "kantenradien", False) or not platziert:
        return []
    from . import geometry
    vorn, hinten = platziert[0], platziert[-1]
    r_vorn = geometry.nasenradius(vorn.profile, wing.NASE_MIN_RADIUS_MM / float(vorn.element.chord_mm)) \
        * float(vorn.element.chord_mm)
    dicke = float(hinten.profile.y_upper[-1] - hinten.profile.y_lower[-1]) * float(hinten.element.chord_mm)
    return ["", "# Kantenradien nach T 2.4.1 (V12): Nase des vordersten Elements mindestens "
                f"{wing.NASE_MIN_RADIUS_MM:g} mm, Hinterkante des letzten halbrund",
            "kante_nase_element = 1",
            f"kante_nase_radius_mm = {r_vorn:.3f}",
            f"hinterkante_rund_element = {len(platziert)}",
            f"hinterkante_dicke_mm = {abs(dicke):.3f}"]


WERKZEUG = Path(__file__).resolve().parent.parent


def aufbau_pfade_pruefen(aufbau: dict) -> dict:
    """aufbau.json eines Laufs auf einem ANDEREN Rechner nutzen (23.11.2026).

    In aufbau.json stehen die Pfade des Rechners, auf dem der Lauf angelegt
    wurde (z. B. C:\\Users\\WS0X\\...). Gibt es sie hier nicht, gelten die
    gleichnamigen Dateien dieses Werkzeugs (Profil-DNA, config/default.yaml).
    """
    a = dict(aufbau)
    dna = Path(str(a.get("dna", "")))
    if not dna.exists():
        name = str(a.get("dna", "")).replace("\\", "/").rsplit("/", 1)[-1] or "profil_dna.npz"
        for kandidat in (WERKZEUG / "data" / "processed" / name, WERKZEUG / "data" / name):
            if kandidat.exists():
                a["dna"] = str(kandidat)
                break
    cfg = str(a.get("fse_config") or "")
    if cfg and not Path(cfg).exists() and (WERKZEUG / "config" / "default.yaml").exists():
        a["fse_config"] = str(WERKZEUG / "config" / "default.yaml")
    return a


def _start_strecken(dna, start: np.ndarray, erbgut, lk, unten, oben, main_index: int) -> np.ndarray:
    """V1 (23.11.2026): Das Startdesign auf die Mindestlaenge strecken (alle
    Sehnen, Overlap und Spalt mit demselben Faktor - wie dd_baubar)."""
    min_laenge = float(getattr(lk, "bauraum_min_laenge_mm", 0.0) or 0.0)
    if min_laenge <= 0.0 or not lk.bauraum_pruefen:
        return start
    n, g = dna.n_modes, optimize.GENE_JE_ELEMENT
    for _ in range(4):
        _v, _gruende, platziert = geometrie_verstoss(dna, start, erbgut, lk)
        if not platziert:
            return start
        punkte = np.vstack([p.contour for p in platziert])
        laenge, hoehe = float(np.ptp(punkte[:, 0])), float(np.ptp(punkte[:, 1]))
        if laenge >= min_laenge - 1e-6:
            return start
        space = lk.bauraum()
        faktor = min(min_laenge / laenge * 1.01, space.depth_mm / laenge * 0.99,
                     space.height_mm / hoehe * 0.99)
        if faktor <= 1.0:
            return start
        neu = start.copy()
        neu[main_index * g + n + 1] *= faktor
        for e in range(lk.elemente):
            if e != main_index:
                neu[e * g + n + 3] *= faktor
                neu[e * g + n + 4] *= faktor
        start = np.clip(neu, unten, oben)
    return start


def parameter_lesen(datei: Path) -> dict[str, float]:
    werte = {}
    for zeile in Path(datei).read_text(encoding="utf-8-sig").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, wert = zeile.split("=", 1)
        werte[name.strip()] = float(wert)
    return werte


def _atomar(datei: Path, text: str) -> None:
    tmp = datei.with_name(datei.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(datei)


def _nummer(text: str, muster: str, vorgabe: int) -> int:
    m = re.search(muster, text)
    return int(m.group(1)) if m else vorgabe


def _panel_bewerten(dna, platziert: list, lk: schleife.Laufkonfiguration,
                    main_index: int) -> dict:
    """Ersatz-Bewertung zum Testen der Kette (siehe Modulkopf)."""
    from . import aero
    werte = {"status": "ok", "verfahren": "panelverfahren + Ersatz-Widerstand (nur Test)"}
    winkel_liste = lk.sweep_liste() or [0.0]
    for i, w in enumerate(winkel_liste, start=1):
        gedreht = wing.drehen(platziert, w, lk.abtriebsrichtung, main_index)
        e = aero.solve(gedreht, ground=False)
        a = float(e.c_abtrieb)
        werte.update({f"konfig_{i}_winkel_grad": w, f"konfig_{i}_status": "ok",
                      f"konfig_{i}_abtrieb": round(a, 5),
                      f"konfig_{i}_widerstand": round(0.02 + 0.01 * a * a, 6),
                      f"konfig_{i}_stationaer": "ja",
                      f"konfig_{i}_cp_min": round(float(e.cp_min), 4)})
    werte["sweep_konfigurationen"] = len(winkel_liste)
    return werte


def kandidat_rechnen(aufbau_datei: Path, ordner: Path, parameter_datei: Path,
                     melden=print, bewertung: str | None = None,
                     sim_bodenabstand_mm: float | None = None,
                     sim_winkel: list[float] | None = None,
                     sim_hoehe: str | None = None) -> dict:
    """Rechnet einen Kandidaten von Parameter.txt bis Postprocessing.txt.

    sim_bodenabstand_mm, sim_winkel, sim_hoehe (Mehrfachbewertung V5,
    tools/dd_hoehen.py): derselbe Fluegel, aber in der Simulation auf einer
    anderen Hoehe, mit einer anderen Winkelreihe bzw. Hoehenregel je Winkel.

    Wirft WerkstattFehler mit einem lesbaren Grund, wenn etwas scheitert.
    Rueckgabe: die Werte, die in Postprocessing.txt stehen.
    """
    aufbau = aufbau_pfade_pruefen(json.loads(Path(aufbau_datei).read_text(encoding="utf-8")))
    bewertung = bewertung or aufbau.get("bewertung", "starccm")
    ordner = Path(ordner)
    lk = schleife.Laufkonfiguration(**aufbau["konfiguration"])
    fse_config = aufbau.get("fse_config") or None
    cfg = config_modul.load(Path(fse_config) if fse_config else None,
                            root=Path(fse_config).parent.parent if fse_config else None)
    dna = parametrization.ProfileDNA.load(Path(aufbau["dna"]))
    main_index = int(aufbau["hauptelement"])
    erbgut = optimize.Erbgut(dna=dna, space=lk.bauraum(), anzahl=lk.elemente,
                             main_index=main_index, grenzen=lk.grenzen(),
                             inverted=lk.abtriebsrichtung,
                             namen=tuple(aufbau["namen_elemente"]))

    # 1. Zahlen -> Erbgut (Zusatzgene wie Gurney_Prozent getrennt, V8)
    werte = parameter_lesen(parameter_datei)
    bekannte_zusatzgene = {z["name"] for z in aufbau.get("zusatzgene", [])}
    zusatz = {n: werte.pop(n) for n in list(werte) if n in bekannte_zusatzgene}
    basis = aufbau["startdesign"]
    form_kennung = None
    stufe2 = aufbau.get("stufe2") or {}
    if stufe2.get("formen"):
        # V7 Stufe 2: Form_Nr waehlt eine der eingefrorenen Formen; frei sind
        # nur die Lagegene. Zusatzgene der Form (Gurney) gelten mit.
        from . import stufe2 as stufe2_modul
        k = stufe2_modul.form_index(zusatz.pop(stufe2_modul.FORM_GEN, 0.0), len(stufe2["formen"]))
        form = stufe2["formen"][k]
        basis = form["erbgut"]
        for n, v in (form.get("zusatzgene") or {}).items():
            zusatz.setdefault(n, float(v))
        form_kennung = f"{k + 1}: {form.get('kennung', '')}"
    genom = np.array(basis, dtype=float)
    index = {n: i for i, n in enumerate(aufbau["gen_namen"])}
    unbekannt = [n for n in werte if n not in index]
    if unbekannt:
        raise WerkstattFehler("Unbekannte Parameter in Parameter.txt: " + ", ".join(unbekannt))
    for name, wert in werte.items():
        genom[index[name]] = wert
    erbgut_datei = {"kennung": ordner.name, "erbgut": [float(v) for v in genom]}
    if form_kennung:
        erbgut_datei["form"] = form_kennung
        melden(f"{ordner.name}: Stufe 2, Form {form_kennung}")
    if zusatz:
        erbgut_datei["zusatzgene"] = {k: float(v) for k, v in zusatz.items()}
    (ordner / "erbgut.json").write_text(json.dumps(erbgut_datei, indent=2) + "\n",
                                        encoding="utf-8")

    # 2. Bauen und pruefen (Bauraum, Spalt, Schlitz - wie der Vorfilter der Schleife).
    # Nicht baubar = kein Fehler, sondern ein Constraint-Verstoss "Geometrie":
    # nicht rechnen, Platzhalter fuer C_D, C_L = 0 (kein Abtrieb).
    pruefer = schleife.Lauf(ordner, dna)
    verstoss, gruende, platziert = geometrie_verstoss(dna, genom, erbgut, lk)
    pareto = aufbau.get("optimierung") == "pareto"
    if verstoss > 0.0:
        post = {"C_D": 1.0, "C_L": 0.0, "Geometrie": round(verstoss, 6)}
        if pareto:
            post["Unnutzbar"] = 1.0
        schleife.schreibe_ergebnis(ordner / schleife.ERGEBNISDATEI,
                                   {"status": "vorfilter", "grund": "; ".join(gruende),
                                    "geometrie_verstoss": round(verstoss, 6)})
        _atomar(ordner / POSTPROCESSING, "".join(f"{k}={v:.10g}\n" for k, v in post.items()))
        melden(f"{ordner.name}: nicht gerechnet - {'; '.join(gruende)} "
               f"(Verstoss {verstoss:.3f})")
        return post
    melden(f"{ordner.name}: Geometrie ok")

    # 3. Uebergabe schreiben (Punktdateien, Uebersicht mit Sweep-Regel)
    # Hoehenvergleich (19.11.2026, Wunsch Marco): Bauraum und Pruefung wie
    # im Lauf, nur in der Simulation sitzt der tiefste Punkt auf einer
    # anderen Hoehe (Nicken/Einfedern am Auto). Derselbe Fluegel, andere Lage.
    if sim_bodenabstand_mm is not None:
        lk = dataclasses.replace(lk, bodenabstand_mm=float(sim_bodenabstand_mm))
        melden(f"{ordner.name}: tiefster Punkt fuer die Simulation auf "
               f"{lk.bodenabstand_mm:.1f} mm")
    if sim_winkel is not None:
        lk = dataclasses.replace(lk, sweep_winkel=[float(w) for w in sim_winkel])
        melden(f"{ordner.name}: Winkel " + " ".join(f"{w:+g}" for w in lk.sweep_liste()))
    if sim_hoehe is not None:
        lk = dataclasses.replace(lk, sweep_hoehe=str(sim_hoehe))
    generation = _nummer(ordner.name, r"G(\d+)", 1)
    kandidat = _nummer(ordner.name, r"(\d+)$", 1)
    solidworks.export_solidworks(platziert, ordner, main_index=main_index,
                                 inverted=lk.abtriebsrichtung, anzahl=lk.punkte_je_seite,
                                 verteilung=lk.verteilung, generation=generation,
                                 kandidat=kandidat, bodenabstand_mm=lk.bodenabstand_mm)
    gurney_zeilen = gurney_uebersicht(aufbau, zusatz, platziert, lk)
    kanten_zeilen = kanten_uebersicht(platziert, lk)
    if gurney_zeilen or kanten_zeilen:
        uebersicht = solidworks.finde_uebersicht(ordner)
        with open(uebersicht, "a", encoding="ascii", newline="\n") as f:
            f.write("\n".join(gurney_zeilen + kanten_zeilen) + "\n")
    if gurney_zeilen:
        melden(f"{ordner.name}: " + gurney_zeilen[1].lstrip("# "))
    if kanten_zeilen:
        melden(f"{ordner.name}: Kantenradien T 2.4.1 - Nase {kanten_zeilen[3].split('=')[1].strip()} mm, "
               f"Hinterkante {kanten_zeilen[5].split('=')[1].strip()} mm dick, rund")
    if lk.sweep_liste():
        pruefer._sweep_eintragen(ordner, platziert, erbgut, lk)

    # 4. Rechnen
    if bewertung == "starccm":
        ok, meldung = treiber.cad_schritt(treiber.CAD_PYTHON, ordner)
        if not ok:
            raise WerkstattFehler(f"CAD: {meldung}")
        ok, meldung = treiber.abgleich_schritt(ordner, 0.20)
        if not ok:
            raise WerkstattFehler(f"Abgleich: {meldung}")
        melden(f"{ordner.name}: Star-CCM+ rechnet")
        ok, meldung = starccm.rechne_fall(ordner, starccm.aus_config(cfg), melden)
        if not ok:
            raise WerkstattFehler(f"Star-CCM+: {meldung}")
    else:
        schleife.schreibe_ergebnis(ordner / schleife.ERGEBNISDATEI,
                                   _panel_bewerten(dna, platziert, lk, main_index))

    # 5. Winkel waehlen (Phis Regel), AOA_results.csv + sweep.csv
    if not schleife.sweep_datei_auswerten(ordner):
        raise WerkstattFehler("keine Ergebnisse der Winkel in ERGEBNIS.txt")
    # [V24] Druckverlauf (Cp-Plot) je Winkel als Bild - Wunsch Phi/Marco 21.11.2026.
    # Nur wenn das Makro Wandtabellen abgelegt hat; ein Fehler hier stoppt nie den Lauf.
    try:
        from . import wand as wand_modul
        bilder = wand_modul.cp_bilder(ordner, namen=list(aufbau.get("namen_elemente", [])) or None,
                                      abtrieb=bool(lk.abtriebsrichtung))
        if bilder:
            melden(f"{ordner.name}: {len(bilder)} Cp-Bild(er) geschrieben")
    except Exception as fehler:            # noqa: BLE001
        melden(f"{ordner.name}: Cp-Bilder nicht moeglich ({fehler})")
    e = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
    if "repraesentant_winkel_grad" not in e:
        raise WerkstattFehler(str(e.get("grund", "kein Winkel gelungen")))

    nutzbar = float(e.get("sweep_abtrieb_nutzbar", e.get("abtrieb")))
    # 23.11.2026 (Wunsch Marco): c_L ist auf 1 m^2 bezogen; zum Vergleich mit
    # der Literatur steht daneben der Wert bezogen auf die Gesamtlaenge (Sehne).
    laenge = float(np.ptp(np.vstack([p.contour for p in platziert])[:, 0]))
    e["gesamtlaenge_mm"] = round(laenge, 3)
    e["abtrieb_sehne"] = round(nutzbar / max(laenge / 1000.0, 1e-9), 5)
    schleife.schreibe_ergebnis(ordner / schleife.ERGEBNISDATEI, e)
    post = {
        "Geometrie": 0.0,
        "C_D": float(e["widerstand"]),
        # Phis Vorzeichen: Abtrieb negativ. Der nutzbare Abtrieb entscheidet
        # ueber die Zulaessigkeit (siehe winkel.py).
        # Ohne nutzbaren Winkel kleiner (sweep_abtrieb_bewertung, 22.11.2026).
        "C_L": -float(e.get("sweep_abtrieb_bewertung", nutzbar)),
        "Winkel_grad": float(e["repraesentant_winkel_grad"]),
        "Abtrieb_bei_Winkel": float(e.get("abtrieb", nutzbar)),
    }
    if isinstance(e.get("rueckstroemung"), float):
        post["Rueckstroemung"] = float(e["rueckstroemung"])
    if pareto:
        # V3: 0 = mindestens ein nutzbarer Winkel, 1 = keiner (Constraint "Nutzbar")
        post["Unnutzbar"] = 0.0 if str(e.get("sweep_winkel_nutzbar", "ja")).lower() == "ja" \
            and float(e.get("sweep_zielverstoss", 0.0) or 0.0) < 1.0 else 1.0
    _atomar(ordner / POSTPROCESSING,
            "".join(f"{k}={v:.10g}\n" for k, v in post.items()))
    melden(f"{ordner.name}: C_D {post['C_D']:.5f}, C_L {post['C_L']:+.4f} "
           f"bei {post['Winkel_grad']:+.2f} Grad")
    return post


# Aufraeumen des Variantenordners (19.11.2026, Wunsch Marco: weniger Dateien
# je Variante). Oben bleibt nur, was Phis Framework und der Mensch zuerst
# brauchen; alles andere wandert in Unterordner. Bilder liegen seit Makro V22
# ohnehin in Bilder/.
DATENORDNER = "Daten"
PROTOKOLLORDNER = "Protokolle"
_DATEN_MUSTER = ("verlauf_*.csv", "residuen.csv", "wand*.csv", "profil*.txt", "sweep.csv", "abgleich.json", "abgleich.txt",
                 "erbgut.json", "gen_*_kandidat_*.txt", "geometrie.step")
_PROTOKOLL_MUSTER = ("star.log", "werkstatt.log", "*.log", "hpc_job.sh")
_BILD_MUSTER = (("netz_*.png", "Bilder/Netzdetails"),)


def aufraeumen(ordner: Path) -> int:
    """Hilfsdateien in Daten/, Protokolle/ und Bilder/Netzdetails/ verschieben.

    Oben bleiben Parameter.txt, Postprocessing.txt, AOA_results.csv,
    ERGEBNIS.txt, FEHLER.txt und die Flags. Gibt die Zahl verschobener
    Dateien zurueck; Fehler beim Verschieben werden uebergangen (dann bleibt
    die Datei eben oben liegen).
    """
    ordner = Path(ordner)
    ziele = [(m, DATENORDNER) for m in _DATEN_MUSTER] + \
            [(m, PROTOKOLLORDNER) for m in _PROTOKOLL_MUSTER] + list(_BILD_MUSTER)
    anzahl = 0
    for muster, unterordner in ziele:
        for datei in sorted(ordner.glob(muster)):
            if not datei.is_file():
                continue
            ziel = ordner / unterordner / datei.name
            try:
                ziel.parent.mkdir(parents=True, exist_ok=True)
                if ziel.exists():
                    ziel.unlink()
                datei.replace(ziel)
                anzahl += 1
            except OSError:
                continue
    return anzahl


def fertig_melden(indicator: Path, ordner: Path) -> None:
    _atomar(Path(indicator), f"status=completed\ncandidate={ordner.name}\n"
                             f"timestamp={datetime.now().isoformat(timespec='seconds')}\n")


def fehler_melden(ordner: Path, grund: str) -> None:
    _atomar(Path(ordner) / FEHLERDATEI, grund.strip() + "\n")
