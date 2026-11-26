"""
Laeufe mit Phis Framework anlegen, die Startgeneration vorbereiten, starten
und beobachten - ohne Qt (wird vom AeroTool, Reiter "Neuer Lauf", und von
tools/dd_projekt_anlegen.py benutzt). Seit 19.11.2026.

Ablauf im AeroTool:

  1. Einstellungen -> anlegen(): aufbau.json + config.json im Projektordner
     (dd_framework/02_Projekte/<Name>), wie bisher dd_projekt_anlegen.py.
  2. Startgeneration(projekt): erste Generation ziehen, ansehen, einzelne
     Entwuerfe neu wuerfeln oder durch bekannte Fluegel ersetzen und als
     startgeneration.json speichern. fse_aero.dd_baubar uebernimmt diese
     Datei als Anfangspopulation (Phis Framework bleibt unveraendert).
  3. starten(): oeffnet 04_Testlauf_ML/DD_Lauf_starten.bat in einem eigenen,
     minimierten Fenster. Die Ausgabe geht in konsole.log - ein Klick ins
     Fenster kann den Lauf so nicht mehr anhalten (Windows-QuickEdit, 19.11.).
  4. status(): liest das LOG des neuesten Laufs (Fortschritt, Restzeit).
  5. stoppen(): beendet das Fenster samt Star-CCM+ (taskkill /T).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from . import config as config_modul
from . import optimize, parametrization, schleife, starccm, werkstatt, wing

WURZEL = Path(__file__).resolve().parent.parent
PROJEKTE = WURZEL / "dd_framework" / "02_Projekte"
STARTGENERATION = "startgeneration.json"
EINSTELLUNGEN = "lauf_einstellungen.json"
FENSTER = "DD-Lauf"
START_BAT = "DD_Lauf_starten.bat"
OPTIMIERUNGEN = ("pareto", "ziel")


# ----------------------------------------------------------------------
# Einstellungen
# ----------------------------------------------------------------------

@dataclass
class Einstellungen:
    """Alles, was man vor einem Lauf festlegt (Reiter "Neuer Lauf")."""
    name: str = "Frontfluegel_Lauf"
    # V3 (Entscheidung Marco 23.11.2026, "Pareto ohne Latte"): "pareto" =
    # NSGA-II mit zwei Zielen (Abtrieb gross, Widerstand klein); ziel_cl gilt
    # dann nicht. "ziel" = wie bis zum 23.11. (GA, Widerstand klein bei
    # mindestens ziel_cl).
    optimierung: str = "pareto"
    ziel_cl: float = 3.0
    # Schalter fuer den Pareto-Lauf: Untergrenze fuer c_L (1 m^2 je Meter
    # Spannweite); 0 = aus (Marco: ohne Latte).
    pareto_untergrenze: float = 0.0
    # Bodenabstand des tiefsten Punkts in der Simulation (bis 23.11. fest
    # 45 mm aus der Config), seit 23b je Lauf einstellbar. Standard bleibt
    # 45 mm; der Kipppunkt-Vorschlag ist seit 23.11. 16:29 aus (Marco).
    bodenabstand_mm: float = 45.0
    # V2 (Entscheidung Marco 23.11.2026): weiter ins Negative, damit ein
    # Entwurf, dessen Abtriebsmaximum schon bei -2 Grad liegt, noch einen
    # nutzbaren Winkel hat (Phis Regel: 1,5 Grad Abstand zur Abloesung).
    winkel: list = field(default_factory=lambda: [-6.0, -4.0, -2.0, 0.0, 2.0])
    # Hoehe je Winkel (V2, 23.11.2026): "tiefster_punkt" = jeder Winkel wird
    # mit dem tiefsten Punkt auf dem Bodenabstand (45 mm) gerechnet, wie der
    # Fluegel spaeter eingebaut wird. Bei -6 Grad wuerde die reine Drehung um
    # die Nase ("nase", bis 23.11.) den tiefsten Punkt im Mittel um 6 mm und
    # bei manchen Entwuerfen unter 30 mm (T 2.2.1) absenken - der Sweep waere
    # dann zugleich ein Hoehen-Sweep ueber den Kipppunkt. Hoehe und Nicken
    # prueft jetzt die Mehrfachbewertung (V5, tools/dd_hoehen.py).
    sweep_hoehe: str = "tiefster_punkt"
    elemente: int = 3                # insgesamt, Slats mitgezaehlt
    slats: int = 0
    population: int = 8
    kinder: int = 4
    generationen: int = 3
    seed: int = 42
    bewertung: str = "starccm"
    timeout_h: float = 4.0
    main_winkel_fest: bool = False
    baubarkeit: bool = True
    # Winkel relativ zum Nachbarn (Entscheidung Marco 19.11.2026)
    winkel_relativ: bool = True
    haupt_winkel: tuple = (-5.0, 20.0)
    # V6 (23.11.2026): 5-25 statt 5-35 Grad. F1-Optimum 2,4-13,7 Grad
    # (Granados-Ortiz 2023), Abloesung ab 40-50 Grad gesamt; in v5 hing c_D am
    # staerksten am Winkel des ersten Flaps (rho 0,66).
    flap_winkel: tuple = (5.0, 25.0)
    slat_winkel: tuple = (-35.0, 5.0)
    winkel_absolut: tuple = (-10.0, 60.0)    # nur ohne winkel_relativ
    # Lage (19.11.2026 enger: die ersten Laeufe hatten Spalte bis 29 mm).
    # V6 (23.11.2026): Spalt bis 20 mm - das Southampton-Optimum (3,2 % c)
    # sind auf 580 mm etwa 19 mm, bei kleiner Re werden Nachlaeufe dicker.
    spalt_mm: tuple = (3.0, 20.0)
    overlap_mm: tuple = (0.0, 25.0)
    # V6 (23.11.2026): Flap-Sehne hoechstens 100 % des Hauptelements (19.11.:
    # 110 %). Motorsport-Versuchsfluegel liegen bei 0,33-1,04.
    flap_sehne_max_prozent: float = 100.0
    # V1 (23.11.2026): Mindestlaenge des ganzen Fluegels (0 = aus).
    min_laenge_mm: float = 560.0
    # V8 (23.11.2026): Gurney-Flap am letzten Element als Zusatzgen.
    # Hoehe 0 bis gurney_max_prozent der Sehne des letzten Elements; gebaut
    # wird er erst ab wing.GURNEY_MIN_PROZENT und wing.GURNEY_MIN_MM - darunter
    # ist er "aus". Bis Test B8 gerechnet ist: aus.
    gurney: bool = False
    gurney_max_prozent: float = 2.0
    # V4 (23.11.2026): Unruhe in drei Klassen, periodisch schwingende Winkel
    # mit gleichmaessiger Schwingung sind nutzbar (unruhe.py; Schwellen
    # vorlaeufig bis Test B3/B4).
    unruhe_klassen: bool = True
    # V12 (Entscheidung Marco 23.11.2026): Kantenradien nach T 2.4.1 - Nase
    # vorn >= 3 mm, Hinterkante hinten >= 2 mm dick und rund, Gurney rund.
    kantenradien: bool = True
    # V13 (Entscheidung Marco 24.11.2026): Literatur-Startentwuerfe in der
    # ersten Generation (Lage der Flaps aus dem Motorsport mit Bodeneffekt),
    # hoechstens ein Viertel der Population. 0 = aus.
    literatur_starts: int = 2
    # Basis-Sim und Kerne gibt der Start mit (DD_Lauf_starten.bat)
    sim: str = ""
    kerne: int = 4                   # je Rechnung - wird beim Start aus kerne_gesamt verteilt
    kerne_gesamt: int = 4            # so viele Kerne darf der Lauf insgesamt nutzen

    def probleme(self) -> list[str]:
        p = []
        if not re.fullmatch(r"[A-Za-z0-9_\-]+", self.name or ""):
            p.append("Projektname nur aus Buchstaben, Ziffern, _ und - (keine Leerzeichen).")
        if self.slats >= self.elemente:
            p.append("Mehr Slats als Elemente.")
        if self.population < 2 or self.kinder < 1 or self.generationen < 0:
            p.append("Population mindestens 2, Kinder mindestens 1.")
        for titel, (u, o) in (("Spalt", self.spalt_mm), ("Overlap", self.overlap_mm),
                              ("Winkel Hauptelement", self.haupt_winkel),
                              ("Winkel Flap", self.flap_winkel),
                              ("Winkel Slat", self.slat_winkel)):
            if float(u) >= float(o):
                p.append(f"{titel}: von muss kleiner als bis sein.")
        if self.spalt_mm[0] < wing.MIN_SLOT_MM - 1e-9:
            p.append(f"Spalt mindestens {wing.MIN_SLOT_MM:g} mm (Fertigung).")
        if not 10.0 <= float(self.flap_sehne_max_prozent) <= 200.0:
            p.append("Flap-Sehne hoechstens: zwischen 10 und 200 % des Hauptelements.")
        if float(self.min_laenge_mm) < 0.0:
            p.append("Mindestlaenge darf nicht negativ sein (0 = aus).")
        if self.sweep_hoehe not in schleife.SWEEP_HOEHEN:
            p.append(f"Hoehe je Winkel '{self.sweep_hoehe}' unbekannt.")
        if self.gurney and not 0.0 < float(self.gurney_max_prozent) <= 5.0:
            p.append("Gurney-Hoehe hoechstens: zwischen 0 und 5 % der Sehne.")
        if self.optimierung not in OPTIMIERUNGEN:
            p.append(f"Optimierung '{self.optimierung}' unbekannt ({', '.join(OPTIMIERUNGEN)}).")
        if self.optimierung == "pareto" and len(self.winkel) < 2:
            p.append("Pareto-Lauf braucht einen Winkel-Sweep (mindestens zwei Winkel).")
        if float(self.pareto_untergrenze) < 0.0:
            p.append("Untergrenze darf nicht negativ sein (0 = aus).")
        if not 0 <= int(self.literatur_starts) <= 10:
            p.append("Literatur-Startentwuerfe: 0 bis 10.")
        if not 30.0 <= float(self.bodenabstand_mm) <= 150.0:
            p.append("Bodenabstand zwischen 30 mm (T 2.2.1) und 150 mm.")
        return p

    @property
    def bewertungen(self) -> int:
        return int(self.population + self.kinder * self.generationen)

    def speichern(self, ordner: Path) -> None:
        (Path(ordner) / EINSTELLUNGEN).write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    @classmethod
    def laden(cls, ordner: Path) -> "Einstellungen | None":
        try:
            d = json.loads((Path(ordner) / EINSTELLUNGEN).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        bekannt = {f for f in cls.__dataclass_fields__}
        e = cls(**{k: v for k, v in d.items() if k in bekannt})
        if "kerne_gesamt" not in d:              # aeltere Projekte (vor 19.11. abends)
            e.kerne_gesamt = int(e.kerne)
        # Projekte von vor dem 23.11.2026: so anzeigen, wie sie gerechnet wurden
        if "sweep_hoehe" not in d:
            e.sweep_hoehe = "nase"
        if "min_laenge_mm" not in d:
            e.min_laenge_mm = 0.0
        if "flap_sehne_max_prozent" not in d:
            e.flap_sehne_max_prozent = 110.0
        if "unruhe_klassen" not in d:
            e.unruhe_klassen = False
        if "optimierung" not in d:
            e.optimierung = "ziel"
        if "kantenradien" not in d:
            e.kantenradien = False
        if "literatur_starts" not in d:
            e.literatur_starts = 0
        for k in ("haupt_winkel", "flap_winkel", "slat_winkel", "winkel_absolut",
                  "spalt_mm", "overlap_mm"):
            setattr(e, k, tuple(getattr(e, k)))
        return e


def _konfiguration(config_pfad: Path | None = None):
    pfad = Path(config_pfad) if config_pfad else WURZEL / "config" / "default.yaml"
    return config_modul.load(pfad if pfad.exists() else None, root=WURZEL), pfad


def laufkonfiguration(e: Einstellungen, cfg) -> schleife.Laufkonfiguration:
    return schleife.Laufkonfiguration(
        elemente=int(e.elemente), slats=int(e.slats),
        abtriebsrichtung=bool(cfg.get("ansicht.abtriebsrichtung")),
        bodenabstand_mm=float(e.bodenabstand_mm),
        stroemung_vorfiltern=False,
        sweep_winkel=[float(w) for w in e.winkel],
        sweep_ziel_abtrieb=None if e.optimierung == "pareto" else float(e.ziel_cl),
        sweep_wahl="pareto" if e.optimierung == "pareto" else "ziel",
        zielgroesse="widerstand", richtung="minimieren",
        winkel_min_grad=float(e.winkel_absolut[0]), winkel_max_grad=float(e.winkel_absolut[1]),
        winkel_relativ=bool(e.winkel_relativ),
        haupt_winkel_min_grad=float(e.haupt_winkel[0]),
        haupt_winkel_max_grad=float(e.haupt_winkel[1]),
        flap_winkel_min_grad=float(e.flap_winkel[0]),
        flap_winkel_max_grad=float(e.flap_winkel[1]),
        slat_winkel_min_grad=float(e.slat_winkel[0]),
        slat_winkel_max_grad=float(e.slat_winkel[1]),
        spalt_von_mm=float(e.spalt_mm[0]), spalt_bis_mm=float(e.spalt_mm[1]),
        overlap_von_mm=float(e.overlap_mm[0]), overlap_bis_mm=float(e.overlap_mm[1]),
        verhaeltnis_max_prozent=float(e.flap_sehne_max_prozent),
        bauraum_min_laenge_mm=float(e.min_laenge_mm),
        sweep_hoehe=str(e.sweep_hoehe),
        unruhe_klassen=bool(e.unruhe_klassen),
        kantenradien=bool(e.kantenradien),
        literatur_starts=int(e.literatur_starts),
        **schleife.bauraum_aus_config(cfg))


def python_befehl() -> str:
    """python.exe statt pythonw.exe (das AeroTool laeuft ohne Konsole)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def anlegen(e: Einstellungen, *, config_pfad: Path | None = None,
            projekte: Path | None = None) -> Path:
    """aufbau.json + config.json (+ lauf_einstellungen.json) anlegen."""
    projekte = PROJEKTE if projekte is None else projekte
    probleme = e.probleme()
    if probleme:
        raise ValueError("\n".join(probleme))
    cfg, cfg_pfad = _konfiguration(config_pfad)
    dna_pfad = cfg.path("pfade.modell")
    dna = parametrization.ProfileDNA.load(dna_pfad)
    lk = laufkonfiguration(e, cfg)
    ordner = Path(projekte) / e.name
    timeout = int(e.timeout_h * 3600) if e.bewertung == "starccm" else 600
    werkstatt.projekt_anlegen(
        ordner, lk, dna_pfad.resolve(), dna, ziel_cl=e.ziel_cl, bewertung=e.bewertung,
        python=python_befehl(), kandidat_skript=WURZEL / "tools" / "dd_kandidat.py",
        fse_config=cfg_pfad.resolve() if cfg_pfad.exists() else None,
        population=e.population, kinder=e.kinder, generationen=e.generationen,
        seed=e.seed, sim_timeout_s=timeout, baubarkeit=e.baubarkeit,
        main_winkel_frei=not e.main_winkel_fest,
        gurney_max_prozent=float(e.gurney_max_prozent) if e.gurney else 0.0,
        pareto=e.optimierung == "pareto", pareto_untergrenze=float(e.pareto_untergrenze))
    e.speichern(ordner)
    return ordner


def laeufe(projekt: Path) -> list[Path]:
    """Die Laeufe (<Datum>_Optimization) eines Projekts, aelteste zuerst."""
    try:
        return sorted((o for o in Path(projekt).iterdir()
                       if o.is_dir() and o.name.endswith("_Optimization")),
                      key=lambda o: o.stat().st_mtime)
    except OSError:
        return []


# ----------------------------------------------------------------------
# Startgeneration
# ----------------------------------------------------------------------

@dataclass
class Entwurf:
    werte: np.ndarray               # freie Parameter, Reihenfolge wie config.json
    herkunft: str = "Zufall"
    hinweis: str = ""


class Startgeneration:
    """Die erste Generation vor dem Start: ziehen, ansehen, austauschen."""

    def __init__(self, projekt: Path):
        from . import dd_baubar
        self.projekt = Path(projekt)
        self.aufbau = json.loads((self.projekt / werkstatt.AUFBAUDATEI).read_text(encoding="utf-8"))
        konfig = json.loads((self.projekt / "config.json").read_text(encoding="utf-8"))
        self.namen = [p["name"] for p in konfig["parameters"]]
        self.anzahl = int(konfig["optimizer"]["population_size"])
        self.seed = int(konfig["optimizer"].get("rng", {}).get("seed", 42))
        self.pruefer = dd_baubar.Baubarkeit(self.projekt / werkstatt.AUFBAUDATEI,
                                            self.namen, startgeneration_lesen=False)
        self.rng = np.random.default_rng(self.seed + 104729)
        self.entwuerfe: list[Entwurf] = []
        # V13: Plaetze 1..literatur bekommen die Lage aus der Literatur
        self.literatur = dd_baubar.anzahl_literatur(
            getattr(self.pruefer.lk, "literatur_starts", 0), self.anzahl)

    # -- erzeugen ---------------------------------------------------------
    def startentwurf(self) -> Entwurf:
        return Entwurf(self.pruefer.zahlen(self.pruefer.start), "Startentwurf")

    def zufall(self) -> Entwurf:
        x = self.pruefer.ziehen(self.rng)
        if x is None:
            x = self.pruefer.zahlen(self.pruefer.start)
            return Entwurf(x, "Startentwurf", "kein baubarer Zufallsentwurf gefunden")
        return Entwurf(x, "Zufall")

    def literatur_entwurf(self, nummer: int) -> Entwurf:
        """V13: Lage der Flaps aus der Literatur, Form und Sehnen zufaellig."""
        x, name = self.pruefer.literatur(nummer, self.rng)
        if x is None:
            e = self.zufall()
            e.hinweis = f"{name}: kein baubarer Entwurf gefunden - Zufall"
            return e
        return Entwurf(x, name)

    def eintrag(self, platz: int) -> Entwurf:
        """Was auf Platz platz gehoert: 0 Startentwurf, dann die Literatur-
        Entwuerfe (V13), danach Zufall."""
        if platz == 0:
            return self.startentwurf()
        if platz <= self.literatur:
            return self.literatur_entwurf(platz - 1)
        return self.zufall()

    def erzeugen(self) -> list[Entwurf]:
        self.entwuerfe = [self.eintrag(i) for i in range(self.anzahl)]
        return self.entwuerfe

    def bekannt(self, ordner: Path) -> Entwurf:
        """Einen gerechneten Fluegel (Kandidaten-/Variantenordner) uebernehmen."""
        x, hinweis, name = bekannter_fluegel(Path(ordner), self.pruefer)
        return Entwurf(x, name, hinweis)

    # -- ansehen ----------------------------------------------------------
    def genom(self, e: Entwurf) -> np.ndarray:
        return self.pruefer.genom(np.asarray(e.werte, dtype=float))

    def geometrie(self, e: Entwurf) -> tuple[list, float, list[str]]:
        """(platzierte Elemente, Verstoss, Gruende) - fuer die Vorschau."""
        v, gruende, platziert = self.pruefer.verstoss(self.genom(e))
        return platziert, v, gruende

    def kennzahlen(self, e: Entwurf) -> dict:
        """Absolute Winkel, Sehnen, Spalt, Overlap je Element (zum Anzeigen)."""
        erbgut = self.pruefer.erbgut
        elemente = erbgut.zu_elementen(self.genom(e))
        return {"namen": [el.name for el in elemente],
                "winkel": [float(el.angle_deg) for el in elemente],
                "sehnen": [float(el.chord_mm) for el in elemente],
                "spalt": [float(el.gap_mm) for el in elemente],
                "overlap": [float(el.overlap_mm) for el in elemente],
                "main": erbgut.main_index}

    # -- speichern --------------------------------------------------------
    def speichern(self) -> Path:
        daten = {"angelegt": datetime.now().isoformat(timespec="seconds"),
                 "parameter": self.namen,
                 "entwuerfe": [{"herkunft": e.herkunft, "hinweis": e.hinweis,
                                "werte": [float(v) for v in e.werte]}
                               for e in self.entwuerfe]}
        datei = self.projekt / STARTGENERATION
        datei.write_text(json.dumps(daten, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
        return datei


def _konfiguration_der_quelle(ordner: Path) -> tuple[dict, list[str]]:
    """Laufkonfiguration und Elementnamen des Laufs, aus dem ein Fluegel kommt."""
    for o in [ordner, *ordner.parents][:6]:
        a = o / werkstatt.AUFBAUDATEI
        if a.exists():
            d = json.loads(a.read_text(encoding="utf-8"))
            return d.get("konfiguration", {}), list(d.get("namen_elemente", []))
        lj = o / "lauf.json"
        if lj.exists():
            d = json.loads(lj.read_text(encoding="utf-8"))
            return d.get("konfiguration", {}), list(d.get("namen", []))
    return {}, []


def bekannter_fluegel(ordner: Path, pruefer) -> tuple[np.ndarray, str, str]:
    """Erbgut eines gerechneten Fluegels in die Parameter dieses Laufs umrechnen.

    Gelesen wird erbgut.json (im Ordner oder in Daten/). Der Winkel steht
    dort so, wie der Quell-Lauf zaehlte (bis 19.11.2026 absolut) - deshalb
    erst in Elemente umrechnen, dann im Schema dieses Laufs wieder zurueck.
    Rueckgabe: (Werte, Hinweis, Name)."""
    datei = next((d for d in (ordner / "erbgut.json", ordner / "Daten" / "erbgut.json")
                  if d.exists()), None)
    if datei is None:
        raise ValueError(f"In {ordner.name} liegt keine erbgut.json (auch nicht in Daten).")
    genom_alt = np.array(json.loads(datei.read_text(encoding="utf-8"))["erbgut"], dtype=float)
    anzahl = len(genom_alt) // optimize.GENE_JE_ELEMENT
    ziel = pruefer.erbgut
    if anzahl != ziel.anzahl:
        raise ValueError(f"{ordner.name} hat {anzahl} Elemente, dieser Lauf {ziel.anzahl}.")
    konfig, namen = _konfiguration_der_quelle(ordner)
    main_alt = namen.index("Hauptelement") if "Hauptelement" in namen else int(
        konfig.get("slats", 0) or 0)
    if main_alt != ziel.main_index:
        raise ValueError(f"{ordner.name}: Hauptelement an Stelle {main_alt + 1}, "
                         f"hier an Stelle {ziel.main_index + 1} (anderer Aufbau mit/ohne Slat).")
    grenzen = optimize.Grenzen(winkel_relativ=bool(konfig.get("winkel_relativ", False)))
    quelle = optimize.Erbgut(dna=ziel.dna, space=ziel.space, anzahl=anzahl,
                             main_index=main_alt, grenzen=grenzen, inverted=ziel.inverted,
                             namen=ziel.namen)
    elemente = quelle.zu_elementen(genom_alt)
    unten, oben = ziel.bereiche()
    roh = []
    # von_elementen ohne Abschneiden, um zu sehen, was die Grenzen veraendern
    haupt = max(float(elemente[ziel.main_index].chord_mm), 1e-6)
    for i, el in enumerate(elemente):
        roh.extend(float(v) for v in el.parameters)
        if i == ziel.main_index:
            roh += [float(el.chord_mm), float(el.angle_deg), 0.0, 0.0]
        else:
            nachbar = elemente[i - 1] if i > ziel.main_index else elemente[i + 1]
            w = float(el.angle_deg) - (float(nachbar.angle_deg) if ziel.grenzen.winkel_relativ
                                       else 0.0)
            roh += [100.0 * float(el.chord_mm) / haupt, w, float(el.overlap_mm),
                    float(el.gap_mm)]
    roh = np.array(roh)
    genom = np.clip(roh, unten, oben)
    geaendert = []
    for i in np.flatnonzero(np.abs(genom - roh) > 1e-6):
        element, groesse, einheit = optimize.gen_bezeichnung(ziel, int(i))
        if i in pruefer.frei:
            geaendert.append(f"{element} {groesse} {roh[i]:.1f}->{genom[i]:.1f} {einheit}".strip())
    hinweis = ("an die Grenzen angepasst: " + "; ".join(geaendert)) if geaendert else ""
    name = _anzeigename(ordner)
    return pruefer.zahlen(genom), hinweis, name


def _anzeigename(ordner: Path) -> str:
    m = re.match(r"^OPT_G(\d+)_[A-Z]+_(\d+)$", ordner.name)
    if m:
        return f"G{int(m.group(1)):02d}-K{int(m.group(2)):02d} ({ordner.parents[2].name})"
    m = re.match(r"^kandidat_(\d+)$", ordner.name)
    if m and re.match(r"^gen_(\d+)$", ordner.parent.name):
        g = int(ordner.parent.name[4:])
        return f"G{g:02d}-K{int(m.group(1)):02d} ({ordner.parent.parent.name})"
    return ordner.name


# ----------------------------------------------------------------------
# Starten, beobachten, abbrechen
# ----------------------------------------------------------------------

def testlauf_ordner() -> Path | None:
    """04_Testlauf_ML (AeroTool_starten.bat setzt FSE_TESTLAUF)."""
    t = os.environ.get("FSE_TESTLAUF", "").strip()
    if t and (Path(t) / START_BAT).exists():
        return Path(t)
    return None


def sim_dateien(testlauf: Path | None) -> list[Path]:
    """Basis-Sims im SharePoint: 00_Basis_freigegeben und 99_Arbeitsstaende/2D_Sim."""
    if testlauf is None:
        return []
    simordner = testlauf.parent.parent
    gefunden = []
    for unter in ("00_Basis_freigegeben", "99_Arbeitsstaende/2D_Sim"):
        try:
            gefunden += [p for p in sorted((simordner / unter).glob("*.sim"))
                         if "Aufnahme" not in p.name and "in_Arbeit" not in p.name]
        except OSError:
            pass
    return gefunden


# ----------------------------------------------------------------------
# Lizenzen und Kerne (Wunsch Marco 19.11.2026: Schluessel im AeroTool
# eintragen, Kerne insgesamt angeben - das Tool verteilt)
# ----------------------------------------------------------------------

KERNE_MIN = 2           # weniger Kerne je Rechnung lohnen sich fuer 3 Winkel nicht


def lizenz_datei() -> Path:
    """Die Schluesseldatei - NUR auf diesem Rechner (%USERPROFILE%\\FSE_Testlauf),
    nie im SharePoint. Dieselbe Datei, die _lizenz.bat liest."""
    eigen = os.environ.get("FSE_LIZENZDATEI", "").strip()     # fuer die Pruefungen
    if eigen:
        return Path(eigen)
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "FSE_Testlauf" / "lizenz_podkey.txt"


def lizenz_vorhanden() -> bool:
    """Liegt mindestens ein Lizenzschluessel lokal? (Nur ob - nie was drinsteht.)"""
    return bool(lizenzen())


def lizenzen() -> list[tuple[str, int]]:
    """[(Schluessel, Rechnungen gleichzeitig), ...] - leer, wenn keine Datei."""
    try:
        return starccm.lies_lizenzdatei(lizenz_datei())
    except (starccm.LizenzFehler, OSError):
        return []


def lizenz_plaetze() -> int:
    return sum(n for _s, n in lizenzen())


def verdeckt(schluessel: str) -> str:
    """Zum Anzeigen: nur die letzten 4 Zeichen."""
    return "••••••" + schluessel[-4:] if len(schluessel) > 8 else "••••••"


def lizenzen_speichern(eintraege: list[tuple[str, int]]) -> Path:
    """Schluessel in die lokale Datei schreiben (ersetzt sie ganz)."""
    zeilen = ["# FSE Lizenzen (Power-on-Demand) - nur auf diesem Rechner, NICHT in SharePoint.",
              "# Je Zeile: SCHLUESSEL  ANZAHL  (Anzahl = Rechnungen, die er gleichzeitig traegt)",
              "# Geschrieben vom AeroTool, Reiter Neuer Lauf -> Lizenzen."]
    for schluessel, anzahl in eintraege:
        schluessel = "".join(str(schluessel).split())
        if len(schluessel) < 6:
            raise ValueError("Ein Schluessel ist zu kurz.")
        if "#" in schluessel:
            raise ValueError("Ein Schluessel darf kein # enthalten.")
        zeilen.append(f"{schluessel}  {max(1, int(anzahl))}")
    datei = lizenz_datei()
    datei.parent.mkdir(parents=True, exist_ok=True)
    tmp = datei.with_name(datei.name + ".tmp")
    tmp.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    os.replace(tmp, datei)
    return datei


def verteilung(kerne_gesamt: int, plaetze: int, kerne_min: int = KERNE_MIN) -> tuple[int, int]:
    """(Rechnungen gleichzeitig, Kerne je Rechnung): so viele Rechnungen,
    wie Lizenzplaetze da sind und Kerne reichen (je mindestens kerne_min),
    die Kerne gleichmaessig verteilt."""
    kerne_gesamt = max(1, int(kerne_gesamt))
    parallel = max(1, min(max(1, int(plaetze)), kerne_gesamt // max(1, int(kerne_min))))
    return parallel, max(1, kerne_gesamt // parallel)


def parallel_setzen(projekt: Path, parallel: int) -> None:
    """simulation.max_parallel_simulations in der config.json des Projekts."""
    datei = Path(projekt) / "config.json"
    konfig = json.loads(datei.read_text(encoding="utf-8"))
    konfig.setdefault("simulation", {})["max_parallel_simulations"] = int(parallel)
    datei.write_text(json.dumps(konfig, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fenstertitel(name: str) -> str:
    return f"{FENSTER} {name}"


def starten(projekt: Path, *, sim: str = "", kerne: int = 4, parallel: int = 1,
            testlauf: Path | None = None) -> None:
    """Lauf in einem eigenen, minimierten Fenster starten (nur Windows).
    kerne = je Rechnung, parallel = Rechnungen gleichzeitig (siehe verteilung)."""
    parallel_setzen(projekt, parallel)
    testlauf = testlauf or testlauf_ordner()
    if testlauf is None:
        raise RuntimeError("04_Testlauf_ML nicht gefunden - das AeroTool ueber "
                           "AeroTool_starten.bat oeffnen.")
    if os.name != "nt":
        raise RuntimeError("Starten geht nur unter Windows (Star-CCM+-Rechner).")
    bat = testlauf / START_BAT
    befehl = (f'start "{fenstertitel(Path(projekt).name)}" /min cmd /c ""{bat}" '
              f'"{Path(projekt).name}" "{WURZEL}" "{sim}" {int(kerne)}"')
    subprocess.Popen(befehl, shell=True, cwd=str(testlauf))


def laeuft(name: str) -> bool | None:
    """Ist das Lauffenster offen? None = unbekannt (nicht Windows)."""
    if os.name != "nt":
        return None
    try:
        roh = subprocess.run(["tasklist", "/V", "/FI", f"WINDOWTITLE eq {fenstertitel(name)}*"],
                             capture_output=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    # Selbst dekodieren: tasklist schreibt in der OEM-Codepage (cp850). Ohne
    # Treffer meldet es auf Deutsch "... ausgefuehrt" mit u-Umlaut = Byte 0x81,
    # das es in cp1252 nicht gibt -> UnicodeDecodeError -> die Anzeige im
    # Reiter blieb nach Laufende stehen (Lauf 19./20.11.2026).
    aus = _text(roh)
    return "cmd.exe" in aus.lower() or "python" in aus.lower()


def _text(roh: bytes) -> str:
    for kodierung in ("cp850", "cp1252", "utf-8"):
        try:
            return roh.decode(kodierung)
        except (UnicodeDecodeError, LookupError):
            continue
    return roh.decode("latin-1", errors="replace")


def stoppen(name: str) -> str:
    """Fenster samt allem, was darin laeuft (Framework, Star-CCM+), beenden."""
    if os.name != "nt":
        return "Abbrechen geht nur unter Windows."
    aus = subprocess.run(["taskkill", "/FI", f"WINDOWTITLE eq {fenstertitel(name)}*", "/T", "/F"],
                         capture_output=True, timeout=60,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return _text(aus.stdout or aus.stderr or b"").strip()


@dataclass
class Status:
    lauf: Path | None = None
    gesamt: int = 0
    fertig: int = 0
    gescheitert: int = 0
    aktuell: str = ""
    generation: int = 0
    beendet: bool = False
    erfolgreich: bool = False
    gestartet: datetime | None = None
    restzeit_s: float | None = None
    zeilen: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        if self.lauf is None:
            return "Noch kein Lauf in diesem Projekt."
        if self.beendet:
            return (f"Fertig: {self.fertig} von {self.gesamt} Kandidaten"
                    + (f", {self.gescheitert} gescheitert" if self.gescheitert else ""))
        t = f"Kandidat {min(self.fertig + 1, self.gesamt)} von {self.gesamt}"
        if self.aktuell:
            t += f" ({self.aktuell})"
        if self.restzeit_s:
            h, m = divmod(int(self.restzeit_s // 60), 60)
            t += f"  ·  noch etwa {h} h {m:02d} min"
        return t


_ABGESCHLOSSEN = re.compile(r"Kandidat '([^']+)' abgeschlossen: (\w+)")
_STARTET = re.compile(r"Kandidat '([^']+)': Starte externen Prozess")
_GESTARTET = re.compile(r"Ausf\S*hrung gestartet: (\S+)")


def _lesen(datei: Path) -> str:
    """Text einer Protokolldatei. konsole.log schreibt Python unter Windows in
    der Codepage (cp1252) - als UTF-8 gelesen wurde aus "fuer" ein "f?r"."""
    roh = Path(datei).read_bytes()
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError:
        return roh.decode("cp1252", errors="replace")


def status(projekt: Path, jetzt: float | None = None) -> Status:
    """Fortschritt des neuesten Laufs aus seinem LOG (und konsole.log)."""
    s = Status()
    alle = laeufe(projekt)
    if not alle:
        return s
    s.lauf = alle[-1]
    try:
        konfig = json.loads((Path(projekt) / "config.json").read_text(encoding="utf-8"))
        s.gesamt = int(konfig["optimizer"].get("maximum_evaluations", 0))
    except (OSError, ValueError, KeyError):
        pass
    text = ""
    for datei in (s.lauf / "02_Prozessdateien" / "LOG", Path(projekt) / "konsole.log"):
        try:
            t = _lesen(datei)
        except OSError:
            continue
        if len(t) > len(text):
            text = t
    zeilen = [z for z in text.splitlines() if z.strip() and not z.startswith("Parameter '")]
    s.zeilen = zeilen[-14:]
    fertig = {}
    for z in zeilen:
        m = _ABGESCHLOSSEN.search(z)
        if m:
            fertig[m.group(1)] = m.group(2)
        m = _STARTET.search(z)
        if m:
            s.aktuell = m.group(1)
        m = _GESTARTET.search(z)
        if m:
            try:
                s.gestartet = datetime.fromisoformat(m.group(1))
            except ValueError:
                pass
        m = re.search(r"Generation (\d+):", z)
        if m:
            s.generation = int(m.group(1))
    s.fertig = len(fertig)
    s.gescheitert = sum(1 for v in fertig.values() if v != "completed")
    if s.aktuell in fertig:
        s.aktuell = ""
    s.erfolgreich = any("Ausf" in z and "erfolgreich" in z for z in zeilen[-5:])
    s.beendet = s.erfolgreich or any(z.startswith(("Traceback", "Fehler:")) for z in zeilen[-30:])
    if s.gestartet and s.fertig and not s.beendet and s.gesamt:
        jetzt = time.time() if jetzt is None else jetzt
        vergangen = jetzt - s.gestartet.timestamp()
        s.restzeit_s = max(vergangen / s.fertig * (s.gesamt - s.fertig), 0.0)
    return s
