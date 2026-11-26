"""HPC-Testplan, Block A und B (Vorschlaege vom 23.11.2026): Nachrechnungen der Referenzfluegel.

Jeder Test rechnet einen oder mehrere fertig gerechnete Fluegel eines Laufs
(Standard: die Referenzen aus Lauf v5) noch einmal - mit genau EINER
Aenderung - und stellt das Ergebnis neben den Wert aus dem Lauf.

    python tools/hpc_tests.py --liste
    python tools/hpc_tests.py --test B3 --aufbau <projekt>/aufbau.json --lauf <lauf> [--parallel 4]
    python tools/hpc_tests.py --test B5 ... --basis <Basis-Kopie mit Transitionsmodell>.sim

Die Rechnung laeuft wie im Lauf ueber die Werkstatt - mit `starccm:
ausfuehrung: hpc` in der config also auf dem HPC, mehrere gleichzeitig mit
--parallel. Ergebnis je Test in <lauf>/05_HPC_Tests/<Test>/:
    <Kandidat>[_<Variante>]/    ein Variantenordner je Rechnung
    Ergebnis_<Test>.csv/.txt    je Winkel c_L, c_D, Klasse, y+, Residuen,
                                Rechenzeit - und die Aenderung zum Lauf in %

Was ein Test aendert, steht in TESTS. Netz- und Laufzeit-Aenderungen gehen
ueber netzrezept.txt im Variantenordner (das Makro liest sie seit V19, die
Basis-Sim bleibt unberuehrt); Physik-Aenderungen (URANS, Transition) brauchen
eine eigene Kopie der Basis-Sim (--basis), die Marco oder Phi von Hand baut.

Bricht ein Test ab, einfach neu starten: fertige Ordner werden uebersprungen.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Lock

import yaml

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))

from fse_aero import optimize, parametrization, schleife, werkstatt  # noqa: E402

import dd_hoehen  # noqa: E402

ORDNER = "05_HPC_Tests"
FLAG = "Simulation_Completed.flag"
# Referenzfluegel aus Lauf v5 (Testplan, Block B): bester nutzbarer, sein
# Nachbar (ein Gen anders), hoechstes c_L (ueberall unruhig). G03-K01 aus v4
# (c_L 3,0, y+ 13,7) liegt in einem anderen Lauf und wird dort mit
# --kandidaten G003_CHILD_0001 gerechnet.
REFERENZEN = ["G005_CHILD_0005", "G004_CHILD_0007", "G005_CHILD_0007"]
_ausgabe = Lock()


@dataclass
class Test:
    kurz: str
    titel: str
    frage: str
    varianten: dict = field(default_factory=lambda: {"": {}})
    referenzen: int = 3          # wie viele der REFERENZEN (Standard)
    braucht_basis: bool = False
    hinweis: str = ""
    # A2: mit derselben Basis wie der Lauf rechnen (sonst misst man die Basis,
    # nicht den Rechner). Gefunden ueber lauf_einstellungen.json und --basis-ordner.
    basis_wie_lauf: bool = False
    # Netzstudie (25.11.2026): jede Variante mit dieser Variante DESSELBEN Fluegels
    # vergleichen statt mit B0/Lauf (die Studie hat ihre eigene Referenzstufe)
    vergleich_variante: str = ""


# Netzstudie N1 (Wunsch Marco 25.11.2026: Tests aus dem AeroTool starten, z. B.
# eine Netzstudie). Nur die Flaechen-Regel "Airfoil" der Basis v4.2 (1,5 mm,
# Proximity 8 Punkte, Search Floor 0,1 mm) - diesen Namen gibt es sicher; ein
# falscher Regelname wuerde im Makro mit klarer Meldung abbrechen. Stufen etwa
# Faktor 1,5. Alle Stufen mit hoechstens 8000 Schritten (Kriterien bleiben an),
# damit feine Netze nicht an der Schrittgrenze haengen bleiben - auch "2_basis",
# deshalb vergleicht N1 mit seiner eigenen Basisstufe statt mit B0.
NETZSTUFEN = {
    "1_grob": ["regel_groesse_mm.Airfoil = 2.25", "regel_naehe_punkte.Airfoil = 6",
               "lauf_max_schritte = 8000"],
    "2_basis": ["lauf_max_schritte = 8000"],
    "3_fein": ["regel_groesse_mm.Airfoil = 1.0", "regel_naehe_punkte.Airfoil = 12",
               "lauf_max_schritte = 8000"],
    "4_sehrfein": ["regel_groesse_mm.Airfoil = 0.67", "regel_naehe_punkte.Airfoil = 16",
                   "regel_naehe_untergrenze_mm.Airfoil = 0.05", "lauf_max_schritte = 8000"],
}


# Je Variante: netzrezept (Zeilen), winkel (Liste oder "lauf"), hoehe
# ("lauf" = wie im Lauf), kerne (HPC), gurney_prozent, hinterkante_mm.
TESTS = {
    "A2": Test("A2", "Gleiche Zahlen wie auf WS0X?",
               "Weicht der HPC (Mixed Precision) um weniger als 0,5 % vom Lauf ab?",
               {"": {"winkel": "lauf"}}, referenzen=1, basis_wie_lauf=True,
               hinweis="rechnet mit derselben Basis wie der Lauf (v5: Basis v1)"),
    "B0": Test("B0", "Referenz mit der aktuellen Basis",
               "Was liefern die Referenzfluegel mit der Basis aus _pfade.bat (seit 23.11. v4.2)? "
               "Vergleichswert fuer B3 bis B10 - Lauf v5 rechnete mit Basis v1.",
               {"": {"winkel": "lauf"}}),
    "A3": Test("A3", "Wie skaliert die Rechenzeit mit den Kernen?",
               "Rechenzeit mit 8, 16 und 32 Kernen - wie viele Rechnungen gleichzeitig lohnen?",
               {"k08": {"winkel": "lauf", "kerne": 8}, "k16": {"winkel": "lauf", "kerne": 16},
                "k32": {"winkel": "lauf", "kerne": 32}}, referenzen=1),
    "B3": Test("B3", "Laengere Rechnung (12 000 Schritte, Kriterien aus)",
               "Verschwindet die Unruhe? Wie stark wandert der Mittelwert? (fuer V4)",
               {"12000": {"winkel": "lauf",
                          "netzrezept": ["lauf_max_schritte = 12000", "lauf_kriterien = aus"]}}),
    "B4": Test("B4", "URANS (zeitgenau)",
               "Schwingt es periodisch? Gleicht das Zeitmittel dem stationaeren Mittel? (fuer V4)",
               {"urans": {"winkel": "lauf"}}, referenzen=2, braucht_basis=True,
               hinweis="Basis-Kopie mit Implicit Unsteady (Marco/Phi): Zeitschritt, innere "
                       "Iterationen und Laufzeit dort einstellen; Reports mitteln ueber die Zeit."),
    "B5": Test("B5", "Transitionsmodell mit y+ <= 1 (duenne erste Zelle)",
               "Aendern sich c_L, c_D und die Reihenfolge der Fluegel, wenn das Gamma-"
               "Transitionsmodell der Basis eine ausreichend duenne erste Zelle bekommt? (fuer V9)",
               {"yplus1": {"winkel": "lauf",
                           "netzrezept": ["regel_prism_streckung.Airfoil = 1.30",
                                          "lauf_max_schritte = 12000"]}},
               hinweis="Die Basis (v1 bis v4.2) rechnet schon mit SST + Gamma-Transition; v4.2 hat "
                       "aber 18 statt 26 Wandschichten (erste Zelle ~0,022 mm, y+ ~2,3). Das Rezept "
                       "macht sie ~0,009 mm (y+ ~1). Eine andere Basis-Kopie geht mit --basis."),
    "B6": Test("B6", "Boden mit 10 statt 1 Wandschicht",
               "Spielt die Bodengrenzschicht bei 45 mm eine Rolle? (fuer V9)",
               {"boden10": {"winkel": "lauf",
                            "netzrezept": ["regel_prism_schichten.Ground = 10",
                                           "regel_prism_dicke_mm.Ground = 3",
                                           "regel_prism_streckung.Ground = 1.3"]}},
               referenzen=2),
    "B7": Test("B7", "Hinterkante 0,5 mm an allen Elementen",
               "Wird es ruhiger? (fuer V6)",
               {"hk05": {"winkel": "lauf", "hinterkante_mm": 0.5}}, referenzen=2),
    "B8": Test("B8", "Gurney 1 % und 2 % am letzten Element",
               "Wie viel c_L, wie viel c_D - und wird das Netz an der Leiste sauber? (fuer V8)",
               {"gurney1": {"winkel": "lauf", "gurney_prozent": 1.0},
                "gurney2": {"winkel": "lauf", "gurney_prozent": 2.0}}, referenzen=1),
    "N1": Test("N1", "Netzstudie am Fluegel (grob - Basis - fein - sehr fein)",
               "Wie stark aendern sich c_L und c_D, wenn das Oberflaechennetz am Fluegel "
               "feiner wird? Ab welcher Stufe ist das Ergebnis netzunabhaengig (< 0,5 %)?",
               {name: {"winkel": "lauf", "netzrezept": zeilen} for name, zeilen in NETZSTUFEN.items()},
               referenzen=1, vergleich_variante="2_basis",
               hinweis="Regel Airfoil: Zielgroesse 2,25 / 1,5 / 1,0 / 0,67 mm, Proximity 6 / 8 / 12 / 16 "
                       "Punkte; je Stufe hoechstens 8000 Schritte. Eigene Rezepte: --rezepte <Ordner> "
                       "(jede .txt-Datei eine Stufe, Zeilen wie netzrezept.txt; eine Stufe namens "
                       "*basis* ist die Referenz). Schneller: --winkel 0."),
    "B10": Test("B10", "Kantenradien nach T 2.4.1 (V12)",
                "Was kosten Nase >= 3 mm am vordersten Element und die runde, mindestens 2 mm "
                "dicke Hinterkante am letzten? (fuer V12)",
                {"kanten": {"winkel": "lauf", "kantenradien": True}}, referenzen=2),
}
# B1/B2 (feiner Sweep, Hoehen) und der Bremsfall: tools/dd_hoehen.py (V5).


def mit_rezepten(test: Test, ordner: Path) -> Test:
    """Test mit den Rezept-Dateien eines Ordners als Varianten (Netzstudie).
    Eine Stufe mit "basis" im Namen wird die Referenz."""
    import dataclasses
    dateien = sorted(Path(ordner).glob("*.txt"))
    if not dateien:
        raise ValueError(f"Keine Rezept-Dateien (*.txt) in {ordner}")
    varianten = {}
    for d in dateien:
        zeilen = [z.strip() for z in d.read_text(encoding="utf-8", errors="replace").splitlines()
                  if z.strip() and not z.strip().startswith("#")]
        varianten[re.sub(r"[^A-Za-z0-9_.-]+", "_", d.stem)] = {"winkel": "lauf", "netzrezept": zeilen}
    referenz = next((n for n in varianten if "basis" in n.lower()), "")
    return dataclasses.replace(test, varianten=varianten, vergleich_variante=referenz,
                               titel=f"{test.titel} - Rezepte aus {Path(ordner).name}")


def mit_winkeln(test: Test, text: str) -> Test:
    """Alle Varianten mit diesen Winkeln (statt wie im Lauf)."""
    import dataclasses
    try:
        winkel = [float(w) for w in re.split(r"[;,\s]+", text.strip()) if w]
    except ValueError:
        raise ValueError(f"Winkel nicht lesbar: {text!r} (z. B. 0 oder -2,0,2)") from None
    if not winkel:
        raise ValueError("Keine Winkel angegeben")
    return dataclasses.replace(test, varianten={n: {**v, "winkel": winkel}
                                                for n, v in test.varianten.items()})


def kandidaten_waehlen(lauf: Path, test: Test, beste: int = 0) -> list[str]:
    """Ohne Angabe: die v5-Referenzen, wenn der Lauf sie hat - sonst (oder mit
    beste > 0) die besten Fluegel des Laufs (wie die Mehrfachbewertung)."""
    _gene, zeilen = dd_hoehen.bewertungen_lesen(lauf)
    ids = {z.get("candidate_id", "") for z in zeilen}
    referenzen = REFERENZEN[:test.referenzen]
    if beste <= 0 and all(any(r in i for i in ids) for r in referenzen):
        return referenzen
    gewaehlt = dd_hoehen.beste_waehlen(zeilen, max(1, beste or test.referenzen))
    if not gewaehlt:
        raise SystemExit("Im Lauf gibt es keinen fertig gerechneten Fluegel.")
    return [z["candidate_id"] for z in gewaehlt]


def _ordnername(kandidat: str, variante: str) -> str:
    return kandidat + (f"_{variante}" if variante else "")


def _lauf_ergebnis(lauf: Path, kandidat: str) -> dict:
    for d in Path(lauf).glob(f"**/{kandidat}/ERGEBNIS.txt"):
        if ORDNER not in d.parts and dd_hoehen.ORDNER not in d.parts:
            return schleife.lies_ergebnis(d)
    return {}


def basis_name(aufbau: dict, basis: str | None = None) -> str:
    """Dateiname der Basis-Sim, mit der gerechnet wird (Override oder Config)."""
    if basis:
        return Path(basis).name
    # Die Start-Dateien kopieren die Basis nach %ARBEIT%\basis.sim - den echten
    # Namen geben sie in FSE_SIM_NAME mit (23.11.2026).
    import os
    echt = os.environ.get("FSE_SIM_NAME", "").strip()
    if echt:
        return echt.replace("\\", "/").split("/")[-1]
    quelle = Path(aufbau.get("fse_config") or WURZEL / "config" / "default.yaml")
    try:
        daten = yaml.safe_load(quelle.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    sim = str((daten.get("starccm") or {}).get("simdatei") or "")
    return Path(sim.replace("\\", "/")).name if sim else ""


def lauf_basis(aufbau_pfad: Path) -> str:
    """Dateiname der Basis-Sim, mit der der Lauf gerechnet wurde (aus
    lauf_einstellungen.json im Projektordner; leer, wenn unbekannt)."""
    datei = Path(aufbau_pfad).parent / "lauf_einstellungen.json"
    try:
        sim = str(json.loads(datei.read_text(encoding="utf-8")).get("sim") or "")
    except (OSError, ValueError):
        return ""
    return sim.replace("\\", "/").split("/")[-1]


def basis_finden(name: str, simordner: str | None) -> Path | None:
    """Die Basis-Sim 'name' in 03_Simulation (00_Basis_freigegeben, 99_Arbeitsstaende/2D_Sim)."""
    if not name or not simordner:
        return None
    for unter in ("00_Basis_freigegeben", "99_Arbeitsstaende/2D_Sim"):
        kandidat = Path(simordner) / unter / name
        if kandidat.exists():
            return kandidat
    return None


def _test_config(aufbau: dict, kurz: str, variante: str, basis: str | None,
                 kerne: int | None) -> str | None:
    """Eine Kopie der config mit anderer Basis-Sim und/oder Kernzahl.

    Liegt in fse-aero/config/, damit relative Pfade darin gleich bleiben."""
    if not basis and not kerne:
        return None
    quelle = Path(aufbau.get("fse_config") or WURZEL / "config" / "default.yaml")
    daten = yaml.safe_load(quelle.read_text(encoding="utf-8")) if quelle.exists() else {}
    daten = copy.deepcopy(daten or {})
    if basis:
        daten.setdefault("starccm", {})["simdatei"] = str(Path(basis).resolve())
    if kerne:
        daten.setdefault("starccm", {})["kerne"] = int(kerne)
        daten.setdefault("hpc", {})["kerne"] = int(kerne)
    ziel = quelle.parent / f"_hpc_test_{kurz}{('_' + variante) if variante else ''}.yaml"
    ziel.write_text("# Automatisch fuer tools/hpc_tests.py - darf geloescht werden\n"
                    + yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return str(ziel)


def _aufbau_fuer(aufbau: dict, test: Test, variante: str, v: dict, basis: str | None,
                 ziel: Path) -> Path:
    """aufbau.json fuer genau diese Variante (Winkel, Hoehe, Gurney, config)."""
    a = copy.deepcopy(aufbau)
    k = a["konfiguration"]
    cfg = _test_config(aufbau, test.kurz, variante, basis if test.braucht_basis or basis else None,
                       v.get("kerne"))
    if cfg:
        a["fse_config"] = cfg
    if v.get("gurney_prozent") is not None and not a.get("zusatzgene"):
        a["zusatzgene"] = [{"name": werkstatt.GURNEY_GEN, "start_value": 0.0, "minimum": 0.0,
                            "maximum": 5.0}]
        from fse_aero import wing
        a["gurney"] = {"max_prozent": 5.0, "min_prozent": wing.GURNEY_MIN_PROZENT,
                       "min_mm": wing.GURNEY_MIN_MM, "dicke_mm": wing.GURNEY_DICKE_MM,
                       "element": "letztes"}
    # Ein Test aendert nur EINE Sache - die Regel fuer die Winkelwahl bleibt
    # die des Laufs, die Unruhe-Klassen werden immer mitgeschrieben (V4).
    k["unruhe_klassen"] = True
    # V12 (B10): Kantenradien nach T 2.4.1 ein; sonst wie im Lauf
    if v.get("kantenradien") is not None:
        k["kantenradien"] = bool(v["kantenradien"])
    datei = ziel / f"aufbau_{test.kurz}{('_' + variante) if variante else ''}.json"
    datei.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return datei


def _hinterkante_setzen(aufbau: dict, gene: list[str], zeile: dict, mm: float) -> dict:
    """Hinterkantendicke aller Elemente auf mm setzen (als Anteil der Sehne)."""
    import numpy as np
    neu = dict(zeile)
    k = schleife.Laufkonfiguration(**aufbau["konfiguration"])
    dna = parametrization.ProfileDNA.load(Path(aufbau["dna"]))
    erbgut = optimize.Erbgut(dna=dna, space=k.bauraum(), anzahl=k.elemente,
                             main_index=int(aufbau["hauptelement"]), grenzen=k.grenzen(),
                             inverted=k.abtriebsrichtung, namen=tuple(aufbau["namen_elemente"]))
    genom = np.array(aufbau["startdesign"], dtype=float)
    index = {n: i for i, n in enumerate(aufbau["gen_namen"])}
    for g in gene:
        if g in index:
            genom[index[g]] = float(zeile[g])
    elemente = erbgut.zu_elementen(genom)
    te_namen = [n for n in aufbau["gen_namen"] if n.endswith("_Hinterkantendicke")]
    u, o = float(dna.te_bounds[0]), float(dna.te_bounds[1])
    for name, el in zip(te_namen, elemente):
        if name in neu:
            neu[name] = str(min(max(float(mm) / float(el.chord_mm), u), o))
    return neu


def ausfuehren(test: Test, aufbau_pfad: Path, lauf: Path, kandidaten: list[str],
               parallel: int, basis: str | None, bewertung: str | None) -> Path:
    aufbau = werkstatt.aufbau_pfade_pruefen(json.loads(Path(aufbau_pfad).read_text(encoding="utf-8")))
    gene, zeilen = dd_hoehen.bewertungen_lesen(lauf)
    gewaehlt = dd_hoehen.bestimmte_waehlen(zeilen, kandidaten)
    ziel = Path(lauf) / ORDNER / test.kurz
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / "basis.txt").write_text(basis_name(aufbau, basis) + "\n", encoding="utf-8")
    auftraege = []
    for z in gewaehlt:
        for variante, v in test.varianten.items():
            ordner = ziel / _ordnername(z["candidate_id"], variante)
            if (ordner / FLAG).exists():
                continue
            auftraege.append((z, variante, v, ordner))
    print(f"{test.kurz}: {test.titel} - {len(auftraege)} Rechnung(en), {parallel} gleichzeitig")

    def rechnen(auftrag) -> bool:
        z, variante, v, ordner = auftrag
        ordner.mkdir(exist_ok=True)
        (ordner / werkstatt.FEHLERDATEI).unlink(missing_ok=True)
        zeile = dict(z)
        if v.get("hinterkante_mm") is not None:
            zeile = _hinterkante_setzen(aufbau, gene, zeile, float(v["hinterkante_mm"]))
        param = ordner / "Parameter.txt"
        dd_hoehen.parameter_schreiben(param, gene, zeile)
        if v.get("gurney_prozent") is not None:
            with open(param, "a", encoding="utf-8", newline="\n") as f:
                f.write(f"{werkstatt.GURNEY_GEN}={float(v['gurney_prozent']):.6g}\n")
        if v.get("netzrezept"):
            (ordner / "netzrezept.txt").write_text(
                f"# {test.kurz} {test.titel} (tools/hpc_tests.py)\n" + "\n".join(v["netzrezept"]) + "\n",
                encoding="ascii")
        aufbau_test = _aufbau_fuer(aufbau, test, variante, v, basis, ziel)
        winkel = None
        if v.get("winkel") == "lauf":
            winkel = None            # Winkel wie im Lauf (aufbau.json)
        elif isinstance(v.get("winkel"), list):
            winkel = v["winkel"]
        log = ordner / "werkstatt.log"

        def melden(text: str) -> None:
            zeile_ = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {test.kurz} {text}"
            with _ausgabe:
                print(zeile_, flush=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(zeile_ + "\n")

        try:
            werkstatt.kandidat_rechnen(aufbau_test, ordner, param, melden=melden,
                                       bewertung=bewertung, sim_winkel=winkel)
            werkstatt.fertig_melden(ordner / FLAG, ordner)
            return True
        except Exception as fehler:      # noqa: BLE001
            melden(f"gescheitert: {type(fehler).__name__}: {fehler}")
            werkstatt.fehler_melden(ordner, f"{fehler}\n\n{traceback.format_exc()}")
            return False
        finally:
            try:
                werkstatt.aufraeumen(ordner)
            except Exception:            # noqa: BLE001
                pass

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        list(pool.map(rechnen, auftraege))
    return zusammenfassen(test, ziel, lauf, gewaehlt, lauf_basis(aufbau_pfad))


def _lies(datei: Path) -> str:
    try:
        return datei.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def zusammenfassen(test: Test, ziel: Path, lauf: Path, gewaehlt: list[dict],
                   basis_lauf: str = "") -> Path:
    """Ergebnis je Winkel neben dem Vergleichswert. Verglichen wird mit B0
    (dieselbe Basis, dieselbe Maschine), wenn B0 mit derselben Basis fertig
    ist - sonst mit dem Lauf (dann steht oben, ob die Basis gleich war)."""
    spalten = ["Kandidat", "Variante", "Winkel_grad", "C_L", "C_L_Vergleich", "Aenderung_C_L_Prozent",
               "C_D", "C_D_Vergleich", "Aenderung_C_D_Prozent", "Klasse", "yplus_max", "Zellen",
               "Residuen_Dekaden", "Rechenzeit_min", "Status"]
    basis_test = _lies(ziel / "basis.txt")
    b0 = ziel.parent / "B0"
    eigen = test.vergleich_variante if test.vergleich_variante in test.varianten else ""
    mit_b0 = (not eigen and test.kurz not in ("A2", "A3", "B0") and b0.is_dir()
              and _lies(b0 / "basis.txt") == basis_test)
    zeilen = []
    for z in gewaehlt:
        if eigen:
            d = ziel / _ordnername(z["candidate_id"], eigen) / schleife.ERGEBNISDATEI
            vergleich = schleife.lies_ergebnis(d) if d.exists() else {}
        elif mit_b0:
            vergleich = (schleife.lies_ergebnis(b0 / z["candidate_id"] / schleife.ERGEBNISDATEI)
                         if (b0 / z["candidate_id"] / schleife.ERGEBNISDATEI).exists() else {})
        else:
            vergleich = _lauf_ergebnis(lauf, z["candidate_id"])
        lauf_k = {round(float(k.get("winkel_grad", 0)), 3): k
                  for k in schleife.sweep_konfigurationen(vergleich)}
        for variante in test.varianten:
            ordner = ziel / _ordnername(z["candidate_id"], variante)
            erg = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI) \
                if (ordner / schleife.ERGEBNISDATEI).exists() else {}
            status = "ok" if (ordner / FLAG).exists() else (
                "Fehler" if (ordner / werkstatt.FEHLERDATEI).exists() else "offen")
            konfig = schleife.sweep_konfigurationen(erg)
            if not konfig:
                zeilen.append({"Kandidat": z["candidate_id"], "Variante": variante or "-",
                               "Status": status})
                continue
            for k in konfig:
                w = round(float(k.get("winkel_grad", 0)), 3)
                ref = lauf_k.get(w, {})

                def prozent(a, b):
                    try:
                        return f"{100.0 * (float(a) / float(b) - 1.0):+.2f}"
                    except (TypeError, ValueError, ZeroDivisionError):
                        return ""
                zeilen.append({
                    "Kandidat": z["candidate_id"], "Variante": variante or "-",
                    "Winkel_grad": f"{w:+g}", "C_L": k.get("abtrieb", ""),
                    "C_L_Vergleich": ref.get("abtrieb", ""),
                    "Aenderung_C_L_Prozent": prozent(k.get("abtrieb"), ref.get("abtrieb")),
                    "C_D": k.get("widerstand", ""), "C_D_Vergleich": ref.get("widerstand", ""),
                    "Aenderung_C_D_Prozent": prozent(k.get("widerstand"), ref.get("widerstand")),
                    "Klasse": k.get("unruhe") or k.get("stationaer", ""),
                    "yplus_max": k.get("yplus_max", ""),
                    "Zellen": k.get("zellen", "") or erg.get("zellen_master", ""),
                    "Residuen_Dekaden": erg.get("residuen_abfall_dekaden", ""),
                    "Rechenzeit_min": f"{float(erg['dauer_s']) / 60:.1f}" if isinstance(
                        erg.get("dauer_s"), float) else "",
                    "Status": status})
    datei = ziel / f"Ergebnis_{test.kurz}.csv"
    dd_hoehen._csv_schreiben(datei, zeilen, spalten)
    if eigen:
        vergleich_text = (f"Verglichen mit der Stufe {eigen} desselben Fluegels (gleiche Basis "
                          f"{basis_test or 'unbekannt'}, gleicher Rechner, gleiche Schrittgrenze).")
    elif mit_b0:
        vergleich_text = f"Verglichen mit B0 (gleiche Basis {basis_test}, gleicher Rechner)."
    elif basis_lauf and basis_test and basis_lauf != basis_test:
        vergleich_text = (f"ACHTUNG: verglichen mit dem Lauf, der mit {basis_lauf} rechnete - dieser "
                          f"Test rechnete mit {basis_test}. Die Aenderung enthaelt also auch den "
                          "Unterschied der Basis. Erst B0 rechnen, dann diesen Test noch einmal "
                          "auswerten (neu starten genuegt, fertige Ordner werden uebersprungen).")
    else:
        vergleich_text = (f"Verglichen mit demselben Winkel im Lauf (Basis "
                          f"{basis_lauf or 'unbekannt'}, dieser Test {basis_test or 'unbekannt'}).")
    (ziel / f"Ergebnis_{test.kurz}.txt").write_text(dd_hoehen._text(zeilen, spalten, [
        f"{test.kurz}: {test.titel}", f"Frage: {test.frage}",
        f"Stand {datetime.now():%d.%m.%Y %H:%M}. c_L bezogen auf 1 m^2.", vergleich_text, ""]),
        encoding="utf-8")
    return datei


def main(argv: list[str] | None = None) -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("--liste", action="store_true", help="alle Tests anzeigen")
    z.add_argument("--test", choices=sorted(TESTS), help="welcher Test")
    z.add_argument("--aufbau", help="aufbau.json des Projekts, aus dem die Fluegel stammen")
    z.add_argument("--lauf", help="Laufordner (..._Optimization) mit evaluations.csv")
    z.add_argument("--kandidaten", default="",
                   help="kommagetrennt (Teil der candidate_id); Standard: Referenzen aus v5")
    z.add_argument("--parallel", type=int, default=1, help="Rechnungen gleichzeitig")
    z.add_argument("--basis", default=None, help="andere Basis-Sim (B4, B5)")
    z.add_argument("--basis-ordner", default=None, dest="basis_ordner",
                   help="03_Simulation im SharePoint - dort sucht A2 die Basis des Laufs")
    z.add_argument("--bewertung", choices=werkstatt.BEWERTUNGEN, default=None,
                   help="panel = nur die Kette pruefen, ohne Star-CCM+")
    z.add_argument("--beste", type=int, default=0,
                   help="ohne --kandidaten: die N besten Fluegel des Laufs statt der v5-Referenzen "
                        "(automatisch, wenn die Referenzen im Lauf fehlen)")
    z.add_argument("--winkel", default="",
                   help="Winkel fuer alle Varianten ueberschreiben, z. B. 0 oder -2,0,2 "
                        "(Standard: wie im Lauf)")
    z.add_argument("--rezepte", default="",
                   help="Netzstudie: Ordner mit Rezept-Dateien (*.txt), jede eine Stufe")
    a = z.parse_args(argv)
    if a.liste or not a.test:
        for t in TESTS.values():
            print(f"{t.kurz}  {t.titel}\n     Frage: {t.frage}\n     Varianten: "
                  + ", ".join(v or "(wie im Lauf)" for v in t.varianten)
                  + (f"\n     braucht --basis: {t.hinweis}" if t.braucht_basis else "")
                  + f"\n     Standard: {t.referenzen} Referenz(en) aus v5\n")
        print("B1/B2 und Bremsfall: tools/dd_hoehen.py (Mehrfachbewertung V5).")
        return 0
    if not a.aufbau or not a.lauf:
        z.error("--aufbau und --lauf angeben")
    test = TESTS[a.test]
    if a.rezepte:
        try:
            test = mit_rezepten(test, Path(a.rezepte))
        except ValueError as fehler:
            z.error(str(fehler))
    if a.winkel.strip():
        try:
            test = mit_winkeln(test, a.winkel)
        except ValueError as fehler:
            z.error(str(fehler))
    if test.braucht_basis and not a.basis and a.bewertung != "panel":
        z.error(f"{test.kurz} braucht --basis <Sim-Datei>. {test.hinweis}")
    kandidaten = [k for k in a.kandidaten.split(",") if k.strip()]
    if not kandidaten:
        kandidaten = kandidaten_waehlen(Path(a.lauf), test, a.beste)
        print(f"{test.kurz}: Fluegel {', '.join(kandidaten)}")
    basis = a.basis
    if test.basis_wie_lauf and not basis and a.bewertung != "panel":
        name = lauf_basis(Path(a.aufbau))
        gefunden = basis_finden(name, a.basis_ordner)
        if gefunden is None:
            z.error(f"{test.kurz} rechnet mit der Basis des Laufs ({name or 'unbekannt'}) - "
                    "nicht gefunden. Mit --basis angeben.")
        basis = str(gefunden)
        print(f"{test.kurz}: Basis wie im Lauf: {gefunden}")
    datei = ausfuehren(test, Path(a.aufbau), Path(a.lauf), kandidaten, a.parallel, basis,
                       a.bewertung)
    print(f"\nFertig: {datei}")
    print(datei.with_suffix(".txt").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
