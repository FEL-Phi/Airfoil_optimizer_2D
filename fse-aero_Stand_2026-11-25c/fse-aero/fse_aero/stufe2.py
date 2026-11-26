"""V7 Stufe 2 - Gen-Sperre (Entscheidung Marco 23.11.2026).

Nach einem normalen Lauf werden die Formen der besten 4-5 Entwuerfe
eingefroren (Profilformen, Hinterkanten, Sehnen - die 42 "Form"-Gene bei drei
Elementen). Frei bleiben nur die Lagegroessen: die Anstellwinkel aller
Elemente und Overlap/Spalt jedes Folgeelements (7 Gene bei drei Elementen).
Ein Zusatzgen "Form_Nr" waehlt, welche der eingefrorenen Formen ein Kandidat
traegt - ein einziger Lauf statt einem je Form; der GA sortiert schwache
Formen von selbst aus.

Wozu (Marco 23.11.): weniger der Fertigung wegen (die Enden vor dem Reifen
bekommen in 3D ohnehin eigene Schnitte) als fuer
  1. den Feinschliff der empfindlichsten Groessen mit wenigen Genen und
  2. die Toleranz: wie gutmuetig eine Form auf andere Winkel und Spalte
     reagiert - das passiert in 3D zum Reifen hin (Verwindung, Endplatte).

Der neue Lauf uebernimmt alles andere vom Quellprojekt (Ziele, Bedingungen,
Laufkonfiguration, Bewertung), damit die Zahlen vergleichbar bleiben.
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from . import optimize, parametrization, schleife, werkstatt

FORM_GEN = "Form_Nr"
STUFE2_PROTOKOLL = "stufe2_formen.txt"


def form_index(wert: float, anzahl: int) -> int:
    """Form_Nr (0 bis anzahl, stetig wie alle Gene) -> Nummer der Form ab 0."""
    if anzahl <= 0:
        raise ValueError("keine Formen")
    try:
        w = float(wert)
    except (TypeError, ValueError):
        w = 0.0
    if not math.isfinite(w):
        w = 0.0
    return int(min(max(math.floor(w), 0), anzahl - 1))


def lage_indizes(aufbau: dict) -> list[int]:
    """Stellen der Lagegene im Erbgut: Winkel jedes Elements, Overlap und Spalt
    jedes Elements ausser dem Hauptelement."""
    lk = schleife.Laufkonfiguration(**aufbau["konfiguration"])
    dna = parametrization.ProfileDNA.load(Path(aufbau["dna"]))
    erbgut = optimize.Erbgut(dna=dna, space=lk.bauraum(), anzahl=lk.elemente,
                             main_index=int(aufbau["hauptelement"]), grenzen=lk.grenzen(),
                             inverted=lk.abtriebsrichtung,
                             namen=tuple(aufbau["namen_elemente"]))
    n, g = dna.n_modes, optimize.GENE_JE_ELEMENT
    stellen = []
    for i in range(lk.elemente):
        stellen.append(erbgut.winkel_gen(i))
        if i != int(aufbau["hauptelement"]):
            stellen += [i * g + n + 3, i * g + n + 4]
    unten, oben = erbgut.bereiche()
    return [s for s in sorted(stellen) if oben[s] - unten[s] > 1e-12]


def bewertungen_lesen(lauf: Path) -> list[dict]:
    datei = next(iter(sorted(Path(lauf).glob("**/evaluations.csv"))), None)
    if datei is None:
        raise FileNotFoundError(f"keine evaluations.csv unter {lauf}")
    with datei.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _zahl(text) -> float | None:
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def nutzbare(zeilen: list[dict]) -> list[dict]:
    """Gerechnet, baubar und mit nutzbarem Winkel (C_L < 0 = Abtrieb nutzbar;
    im Pareto-Lauf zusaetzlich constraint_Nutzbar erfuellt)."""
    gut = []
    for z in zeilen:
        if str(z.get("status", "")).lower() != "completed":
            continue
        if (_zahl(z.get("constraint_Baubar_violation")) or 0.0) > 0.0:
            continue
        if (_zahl(z.get("constraint_Nutzbar_violation")) or 0.0) > 0.0:
            continue
        cd, cl = _zahl(z.get("C_D")), _zahl(z.get("C_L"))
        if cd is None or (cl is not None and cl >= 0.0):
            continue
        gut.append(z)
    return gut


def pareto_verteilt(zeilen: list[dict], anzahl: int) -> list[dict]:
    """anzahl Entwuerfe, ueber die Pareto-Reihe (Widerstand klein, Abtrieb gross)
    verteilt; reicht die Reihe nicht, kommen die mit dem meisten Abtrieb dazu.
    Ohne C_L-Spalte (alte Laeufe): die mit dem kleinsten Widerstand."""
    kandidaten = nutzbare(zeilen)
    if not kandidaten:
        return []
    if any(_zahl(z.get("C_L")) is None for z in kandidaten):
        return sorted(kandidaten, key=lambda z: _zahl(z["C_D"]))[:anzahl]
    punkte = [(_zahl(z["C_D"]), _zahl(z["C_L"]), z) for z in kandidaten]
    front = [p for p in punkte
             if not any(q[0] <= p[0] and q[1] <= p[1] and (q[0] < p[0] or q[1] < p[1])
                        for q in punkte)]
    front.sort(key=lambda p: p[1])            # meister Abtrieb zuerst (C_L am kleinsten)
    gewaehlt: list[dict] = []
    if len(front) <= anzahl:
        gewaehlt = [p[2] for p in front]
    else:
        stellen = np.linspace(0, len(front) - 1, anzahl)
        for s in stellen:
            z = front[int(round(s))][2]
            if z not in gewaehlt:
                gewaehlt.append(z)
    rest = sorted((p for p in punkte if p[2] not in gewaehlt), key=lambda p: p[1])
    for p in rest:
        if len(gewaehlt) >= anzahl:
            break
        gewaehlt.append(p[2])
    return gewaehlt[:anzahl]


def bestimmte(zeilen: list[dict], kennungen: list[str]) -> list[dict]:
    gewaehlt = []
    for k in kennungen:
        k = k.strip()
        if not k:
            continue
        treffer = [z for z in zeilen if k in z.get("candidate_id", "")]
        if not treffer:
            raise ValueError(f"Kandidat {k} nicht in evaluations.csv")
        gewaehlt.append(treffer[0])
    return gewaehlt


def form_aus_zeile(aufbau: dict, zeile: dict) -> dict:
    """Ganzes Erbgut (und Zusatzgene wie Gurney) eines Kandidaten aus seiner
    Zeile in evaluations.csv; fehlende Gene vom Startdesign des Quellprojekts."""
    genom = np.array(aufbau["startdesign"], dtype=float)
    index = {n: i for i, n in enumerate(aufbau["gen_namen"])}
    for name, i in index.items():
        v = _zahl(zeile.get(name))
        if v is not None:
            genom[i] = v
    zusatz = {}
    for z in aufbau.get("zusatzgene", []):
        v = _zahl(zeile.get(z["name"]))
        if v is not None and z["name"] != FORM_GEN:
            zusatz[z["name"]] = v
    return {"kennung": zeile.get("candidate_id", ""), "erbgut": [float(v) for v in genom],
            "zusatzgene": zusatz, "C_D": _zahl(zeile.get("C_D")), "C_L": _zahl(zeile.get("C_L"))}


def anlegen(quelle: Path, lauf: Path, ziel: Path, *, kandidaten: list[str] | None = None,
            anzahl: int = 5, population: int = 16, kinder: int = 8, generationen: int = 8,
            seed: int = 42, bodenabstand_mm: float | None = None) -> Path:
    """Projekt fuer Stufe 2 anlegen: aufbau.json + config.json in ziel.

    quelle: Projektordner des ersten Laufs (aufbau.json, config.json);
    lauf: dessen fertiger Lauf (..._Optimization) mit evaluations.csv.
    Rueckgabe: der Projektordner."""
    quelle, lauf, ziel = Path(quelle), Path(lauf), Path(ziel)
    aufbau_q = werkstatt.aufbau_pfade_pruefen(
        json.loads((quelle / werkstatt.AUFBAUDATEI).read_text(encoding="utf-8")))
    config_q = json.loads((quelle / "config.json").read_text(encoding="utf-8"))
    if aufbau_q.get("stufe2"):
        raise ValueError("Das Quellprojekt ist schon eine Stufe 2.")
    zeilen = bewertungen_lesen(lauf)
    wahl = bestimmte(zeilen, kandidaten) if kandidaten else pareto_verteilt(zeilen, anzahl)
    if len(wahl) < 1:
        raise ValueError("Keine nutzbaren Entwuerfe im Lauf - nichts einzufrieren.")
    formen = [form_aus_zeile(aufbau_q, z) for z in wahl]

    # Jede Form muss so, wie sie ist, baubar sein (sonst waere der Lauf schief).
    lk = schleife.Laufkonfiguration(**{**aufbau_q["konfiguration"], "bauraum_min_laenge_mm": 0.0,
                                       **({"bodenabstand_mm": float(bodenabstand_mm)}
                                          if bodenabstand_mm is not None else {})})
    dna = parametrization.ProfileDNA.load(Path(aufbau_q["dna"]))
    erbgut = optimize.Erbgut(dna=dna, space=lk.bauraum(), anzahl=lk.elemente,
                             main_index=int(aufbau_q["hauptelement"]), grenzen=lk.grenzen(),
                             inverted=lk.abtriebsrichtung,
                             namen=tuple(aufbau_q["namen_elemente"]))
    for f in formen:
        v, gruende, _ = werkstatt.geometrie_verstoss(dna, np.array(f["erbgut"]), erbgut, lk)
        f["baubar"] = v == 0.0
        if v > 0.0:
            raise ValueError(f"{f['kennung']} ist so nicht baubar: {'; '.join(gruende)}")

    stellen = lage_indizes(aufbau_q)
    namen = [aufbau_q["gen_namen"][s] for s in stellen]
    grenzen_q = {p["name"]: p for p in config_q["parameters"]}
    unten, oben = erbgut.bereiche()
    parameter = []
    for s, n in zip(stellen, namen):
        p = grenzen_q.get(n, {"minimum": float(unten[s]), "maximum": float(oben[s])})
        parameter.append({"name": n, "start_value": float(formen[0]["erbgut"][s]),
                          "minimum": float(p["minimum"]), "maximum": float(p["maximum"])})
    form_gen = {"name": FORM_GEN, "start_value": 0.5, "minimum": 0.0,
                "maximum": float(len(formen))}
    parameter.append(dict(form_gen))

    ziel.mkdir(parents=True, exist_ok=True)
    aufbau = dict(aufbau_q)
    aufbau["angelegt"] = datetime.now().isoformat(timespec="seconds")
    aufbau["programm"] = "fse-aero Werkstatt fuer das DD-Framework - Stufe 2 (V7, Gen-Sperre)"
    # Mindestlaenge (V1) aus: Mit festen Sehnen aendert nur die Lage die
    # Laenge um wenige mm - V1 sollte die Formsuche in den Bauraum ziehen,
    # in Stufe 2 wuerde sie nur Kinder verwerfen. Hoechstlaenge bleibt.
    aufbau["konfiguration"] = {**aufbau_q["konfiguration"], "bauraum_min_laenge_mm": 0.0,
                               **({"bodenabstand_mm": float(bodenabstand_mm)}
                                  if bodenabstand_mm is not None else {})}
    aufbau["startdesign"] = list(formen[0]["erbgut"])
    aufbau["zusatzgene"] = [form_gen]
    aufbau["stufe2"] = {"quelle_projekt": str(quelle), "quelle_lauf": str(lauf),
                        "freie_gene": namen, "formen": formen}
    (ziel / werkstatt.AUFBAUDATEI).write_text(
        json.dumps(aufbau, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    config = json.loads(json.dumps(config_q))
    config["project"] = {"name": ziel.name}
    config["parameters"] = parameter
    neu_aufbau = str((ziel / werkstatt.AUFBAUDATEI).resolve())
    # Befehl und Werkzeugpfad von DIESEM Rechner (das Quellprojekt kann von
    # WS0X oder dem HPC-Rechner stammen)
    from . import dd_lauf
    config["simulation"]["command"] = [
        dd_lauf.python_befehl(), str(dd_lauf.WURZEL / "tools" / "dd_kandidat.py"),
        "--aufbau", neu_aufbau, "{variant_directory}", "{parameter_file}", "{indicator_file}"]
    opt = config["optimizer"]
    opt.update({"population_size": int(population), "offspring_size": int(kinder),
                "maximum_generations": int(generationen),
                "maximum_evaluations": int(population + kinder * generationen)})
    opt["rng"] = {"mode": "fixed", "seed": int(seed)}
    if isinstance(opt.get("dd_baubarkeit"), dict):
        opt["dd_baubarkeit"]["aufbau"] = neu_aufbau
        opt["dd_baubarkeit"]["werkzeug"] = str(dd_lauf.WURZEL)
    if isinstance(config.get("doe"), dict):
        config["doe"]["number_of_samples"] = int(population)
        config["doe"]["rng"] = {"mode": "fixed", "seed": int(seed)}
    (ziel / "config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Fuer das AeroTool (Reiter "Neuer Lauf"): Einstellungen des Quellprojekts
    e = dd_lauf.Einstellungen.laden(quelle)
    if e is not None:
        e.name = ziel.name
        e.population, e.kinder, e.generationen, e.seed = population, kinder, generationen, seed
        if bodenabstand_mm is not None:
            e.bodenabstand_mm = float(bodenabstand_mm)
        e.speichern(ziel)

    zeilen_text = [f"Stufe 2 (V7) aus {quelle.name} / {lauf.name} - {aufbau['angelegt']}",
                   f"Frei: {', '.join(namen)} und {FORM_GEN} (0 bis {len(formen)})",
                   "Mindestlaenge (V1) in Stufe 2 aus - die Sehnen sind fest.", "",
                   "Form  Kandidat                       C_L        C_D"]
    for k, f in enumerate(formen, start=1):
        cl = "" if f["C_L"] is None else f"{f['C_L']:+.4f}"
        cd = "" if f["C_D"] is None else f"{f['C_D']:.5f}"
        zeilen_text.append(f"{k:>4}  {f['kennung']:<30} {cl:>9}  {cd:>9}")
    (ziel / STUFE2_PROTOKOLL).write_text("\n".join(zeilen_text) + "\n", encoding="utf-8")
    return ziel
