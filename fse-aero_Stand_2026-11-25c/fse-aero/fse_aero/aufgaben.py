"""
Tests und Studien aus dem AeroTool starten (Wunsch Marco 25.11.2026) - ohne Qt.

Bisher gab es dafuer nur Startdateien in 04_Testlauf_ML (HPC_Tests_starten.bat,
Mehrfachbewertung_starten.bat, ...), in denen man Werte von Hand aendern musste.
Hier steht jede Aufgabe mit ihren Einstellungen (AUFGABEN); der Reiter "Tests"
im AeroTool baut daraus das Formular.

Ablauf beim Starten:
  1. Ein Auftrag-Ordner %USERPROFILE%\\FSE_Testlauf\\Aufgaben\\<Zeit>_<Aufgabe>
     mit auftrag.json (Befehl, Ergebnisordner).
  2. Aufgaben mit Star-CCM+ (unter Windows): 04_Testlauf_ML\\Aufgabe_starten.bat
     in einem eigenen, minimierten Fenster - sie bereitet Star-CCM+, Basis-Sim,
     Kerne und Lizenz genau so vor wie beim "Lauf starten" und ruft dann
     tools/aufgabe.py auf. Aufgaben ohne Star-CCM+ startet das AeroTool selbst.
  3. tools/aufgabe.py schreibt zustand.json (PID, Start, Ende, Rueckgabe) und
     protokoll.log. Das AeroTool liest beides - auch nach einem Neustart.
  4. Anhalten beendet tools/aufgabe.py samt allem, was es gestartet hat
     (Star-CCM+), wie das Abbrechen eines Laufs.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

WURZEL = Path(__file__).resolve().parent.parent
START_BAT = "Aufgabe_starten.bat"
FENSTER = "DD-Aufgabe"
AUFTRAG = "auftrag.json"
ZUSTAND = "zustand.json"
PROTOKOLL = "protokoll.log"
STARTPROTOKOLL = "start.log"        # was Aufgabe_starten.bat vor Python meldet


def arbeitsordner() -> Path:
    """%USERPROFILE%\\FSE_Testlauf (wie _pfade.bat) - nur auf diesem Rechner."""
    eigen = os.environ.get("FSE_ARBEIT", "").strip()           # fuer die Pruefungen
    if eigen:
        return Path(eigen)
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "FSE_Testlauf"


def auftraege_ordner() -> Path:
    return arbeitsordner() / "Aufgaben"


def projekte_ordner() -> Path:
    """dd_framework/02_Projekte des Werkzeugs (FSE_PROJEKTE nur fuer Pruefungen)."""
    eigen = os.environ.get("FSE_PROJEKTE", "").strip()
    return Path(eigen) if eigen else WURZEL / "dd_framework" / "02_Projekte"


# ----------------------------------------------------------------------
# Laeufe finden (lokal und im SharePoint)
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class Lauf:
    projekt: Path            # Ordner mit aufbau.json
    lauf: Path               # ..._Optimization
    ort: str                 # "lokal" oder "SharePoint"

    @property
    def anzeige(self) -> str:
        return f"{self.projekt.name}  ·  {self.lauf.name.replace('_Optimization', '')}  ({self.ort})"


def _suchorte(testlauf: Path | None) -> list[tuple[Path, str]]:
    orte = [(projekte_ordner(), "lokal")]
    if testlauf is not None:
        simordner = Path(testlauf).parent.parent            # 03_Simulation
        orte += [(simordner / "03_Studien", "SharePoint"),
                 (simordner.parent / "09_Persoenlich" / "Marco", "SharePoint")]
    return orte


def laeufe_finden(testlauf: Path | None = None) -> list[Lauf]:
    """Alle fertigen oder laufenden Laeufe mit Phis Framework (neueste zuerst)."""
    gefunden: list[Lauf] = []
    for ort, art in _suchorte(testlauf):
        try:
            projekte = [p for p in ort.iterdir() if (p / "aufbau.json").exists()]
        except OSError:
            continue
        for p in projekte:
            try:
                for l in p.iterdir():
                    if l.is_dir() and l.name.endswith("_Optimization"):
                        gefunden.append(Lauf(p, l, art))
            except OSError:
                continue

    def zeit(x: Lauf) -> float:
        try:
            return x.lauf.stat().st_mtime
        except OSError:
            return 0.0
    gefunden.sort(key=zeit, reverse=True)
    return gefunden


# ----------------------------------------------------------------------
# Aufgaben
# ----------------------------------------------------------------------

@dataclass
class Feld:
    name: str
    titel: str
    art: str                      # lauf, auswahl, text, zahl, schalter, ordner, datei
    vorgabe: object = ""
    hilfe: str = ""
    auswahl: list = field(default_factory=list)      # [(wert, text)]
    minimum: int = 0
    maximum: int = 999
    # nur zeigen, wenn diese Bedingung fuer die aktuellen Werte gilt
    sichtbar: Callable[[dict], bool] | None = None


@dataclass
class Aufgabe:
    schluessel: str
    titel: str
    gruppe: str
    text: str                     # was passiert, einfach erklaert
    felder: list[Feld]
    befehl: Callable[[dict], list[str]]                   # Python-Aufruf ab WURZEL
    ergebnis: Callable[[dict], Path | None] = lambda w: None
    rechnungen: Callable[[dict], int | None] = lambda w: None
    star: bool = True             # braucht Star-CCM+ (Lizenz, Basis-Sim)
    interaktiv: bool = False      # stellt Fragen im schwarzen Fenster
    bat: str = ""                 # interaktiv: diese Startdatei in 04_Testlauf_ML oeffnen


def _lauf(w: dict) -> Lauf:
    l = w.get("lauf")
    if not isinstance(l, Lauf):
        raise ValueError("Kein Lauf gewaehlt.")
    return l


def _liste(text: str) -> str:
    return ",".join(t.strip() for t in re.split(r"[;,\s]+", str(text or "")) if t.strip())


def _hpc_tests():
    sys.path.insert(0, str(WURZEL / "tools"))
    import hpc_tests          # noqa: WPS433
    return hpc_tests


def _dd_hoehen():
    sys.path.insert(0, str(WURZEL / "tools"))
    import dd_hoehen          # noqa: WPS433
    return dd_hoehen


def _test_auswahl() -> list[tuple[str, str]]:
    t = _hpc_tests().TESTS
    return [(k, f"{k}  ·  {v.titel}") for k, v in t.items() if k != "N1"]


def _kandidaten_anzahl(w: dict, standard: int) -> int:
    k = _liste(w.get("kandidaten", ""))
    if k:
        return len(k.split(","))
    return int(w.get("beste") or 0) or standard


def _befehl_hpc_test(w: dict, test: str | None = None) -> list[str]:
    l = _lauf(w)
    test = test or str(w.get("test") or "B0")
    b = ["tools/hpc_tests.py", "--test", test, "--aufbau", str(l.projekt / "aufbau.json"),
         "--lauf", str(l.lauf), "--parallel", str(int(w.get("parallel") or 1))]
    if _liste(w.get("kandidaten", "")):
        b += ["--kandidaten", _liste(w["kandidaten"])]
    elif int(w.get("beste") or 0) > 0:
        b += ["--beste", str(int(w["beste"]))]
    if str(w.get("winkel", "")).strip():
        b += ["--winkel", _liste(w["winkel"])]
    if str(w.get("rezepte", "")).strip():
        b += ["--rezepte", str(w["rezepte"]).strip()]
    if str(w.get("basis", "")).strip():
        b += ["--basis", str(w["basis"]).strip()]
    if w.get("basis_ordner"):
        b += ["--basis-ordner", str(w["basis_ordner"])]
    if w.get("bewertung") == "panel":
        b += ["--bewertung", "panel"]
    return b


def _rechnungen_hpc_test(w: dict, test: str | None = None) -> int | None:
    try:
        t = _hpc_tests().TESTS[test or str(w.get("test") or "B0")]
    except KeyError:
        return None
    varianten = len(t.varianten)
    rezepte = str(w.get("rezepte", "")).strip()
    if rezepte:
        varianten = len(list(Path(rezepte).glob("*.txt"))) or varianten
    return _kandidaten_anzahl(w, t.referenzen) * varianten


def _befehl_hoehen(w: dict) -> list[str]:
    l = _lauf(w)
    b = ["tools/dd_hoehen.py", "--aufbau", str(l.projekt / "aufbau.json"), "--lauf", str(l.lauf),
         "--hoehen", _liste(w.get("hoehen") or _dd_hoehen().HOEHEN_STANDARD),
         "--winkel", (str(w.get("winkel") or "").strip().lower()
                      if str(w.get("winkel") or "").strip().lower() in ("lauf", "kipp")
                      else _liste(w.get("winkel") or _dd_hoehen().WINKEL_STANDARD)),
         "--hoehe-je-winkel", str(w.get("hoehe_je_winkel") or "tiefster_punkt"),
         "--parallel", str(int(w.get("parallel") or 1))]
    if _liste(w.get("kandidaten", "")):
        b += ["--kandidaten", _liste(w["kandidaten"])]
    else:
        b += ["--anzahl", str(int(w.get("anzahl") or 4))]
    if w.get("kipppunkt"):
        b.append("--kipppunkt")
    if w.get("bewertung") == "panel":
        b += ["--bewertung", "panel"]
    return b


def _rechnungen_hoehen(w: dict) -> int | None:
    n = _kandidaten_anzahl({"kandidaten": w.get("kandidaten"), "beste": w.get("anzahl")}, 4)
    return n * max(1, len(_liste(w.get("hoehen") or _dd_hoehen().HOEHEN_STANDARD).split(",")))


def _befehl_stufe2(w: dict) -> list[str]:
    l = _lauf(w)
    b = ["tools/dd_stufe2.py", str(l.projekt), "--lauf", str(l.lauf),
         "--population", str(int(w.get("population") or 16)),
         "--kinder", str(int(w.get("kinder") or 8)),
         "--generationen", str(int(w.get("generationen") or 8)),
         "--seed", str(int(w.get("seed") or 42)), "--projekte", str(projekte_ordner())]
    if _liste(w.get("kandidaten", "")):
        b += ["--kandidaten", _liste(w["kandidaten"])]
    else:
        b += ["--anzahl", str(int(w.get("anzahl") or 5))]
    if str(w.get("name", "")).strip():
        b += ["--name", re.sub(r"[^A-Za-z0-9_.-]+", "_", str(w["name"]).strip())]
    if int(w.get("bodenabstand") or 0) > 0:
        b += ["--bodenabstand", str(int(w["bodenabstand"]))]
    return b


def _ziel_stufe2(w: dict) -> Path | None:
    l = w.get("lauf")
    if not isinstance(l, Lauf):
        return None
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(w.get("name") or "").strip()) or f"{l.projekt.name}_Stufe2"
    return projekte_ordner() / name


BEWERTUNG = Feld("bewertung", "Rechnen mit", "auswahl", "starccm",
                 "Star-CCM+ = echte Rechnung. Nur Kette pruefen = ohne Star-CCM+ in Sekunden "
                 "(prueft Geometrie und Ablauf, Zahlen sind nicht aussagekraeftig).",
                 auswahl=[("starccm", "Star-CCM+"), ("panel", "Nur Kette prüfen (ohne Star-CCM+)")])
PARALLEL = Feld("parallel", "Rechnungen gleichzeitig", "zahl", 1,
                "So viele Rechnungen auf einmal - hoechstens so viele, wie Lizenzplaetze da sind.",
                minimum=1, maximum=16)
LAUF = Feld("lauf", "Lauf", "lauf", None, "Aus diesem Lauf stammen die Fluegel.")
KANDIDATEN = Feld("kandidaten", "Flügel (leer = automatisch)", "text", "",
                  "Kandidaten, kommagetrennt, z. B. G005_CHILD_0005, G004_CHILD_0007. Leer: in Lauf v5 "
                  "die Referenzfluegel des Testplans, sonst die besten des Laufs.")
BESTE = Feld("beste", "Sonst die besten", "zahl", 0,
             "0 = wie im Testplan (v5-Referenzen bzw. so viele, wie der Test vorsieht).",
             minimum=0, maximum=20)


def _aufgaben() -> list[Aufgabe]:
    ht = _hpc_tests()
    dh = _dd_hoehen()
    return [
        Aufgabe(
            "hpc_test", "Test aus dem Testplan (A2 … B10)", "Rechnen",
            "Rechnet fertige Flügel eines Laufs noch einmal - mit genau EINER Änderung - und "
            "stellt das Ergebnis neben den Vergleichswert. B0 zuerst: Referenz mit der aktuellen "
            "Basis; B3 bis B10 vergleichen sich dann mit B0. Rechnet lokal oder auf dem HPC, je "
            "nachdem, was in HPC einrichten eingestellt ist.",
            [Feld("test", "Test", "auswahl", "B0", "", auswahl=_test_auswahl()), LAUF, KANDIDATEN, BESTE,
             Feld("basis", "Andere Basis-Sim (nur B4/B5)", "datei", "",
                  "B4 braucht eine Basis-Kopie mit URANS. Sonst leer lassen = Basis wie bei "
                  "'Lauf starten' (seit 23.11. v4.2).",
                  sichtbar=lambda w: w.get("test") in ("B4", "B5")),
             Feld("winkel", "Winkel (leer = wie im Lauf)", "text", "",
                  "z. B. 0 oder -2,0,2 - schneller, wenn nur ein Winkel interessiert."),
             PARALLEL, BEWERTUNG],
            _befehl_hpc_test,
            ergebnis=lambda w: (_lauf(w).lauf / ht.ORDNER / str(w.get("test") or "B0"))
            if isinstance(w.get("lauf"), Lauf) else None,
            rechnungen=_rechnungen_hpc_test),
        Aufgabe(
            "netzstudie", "Netzstudie am Flügel", "Rechnen",
            "Rechnet einen Flügel mit immer feinerem Oberflächennetz: grob, Basis, fein, sehr fein "
            "(Regel Airfoil der Basis v4.2: 2,25 / 1,5 / 1,0 / 0,67 mm, Proximity 6 / 8 / 12 / 16). "
            "Ändert sich c_L von fein zu sehr fein um weniger als 0,5 %, ist das Netz fein genug. "
            "Eigene Stufen: Ordner mit Rezept-Dateien wählen (jede .txt eine Stufe, Zeilen wie "
            "netzrezept.txt; eine Datei mit 'basis' im Namen ist die Referenz).",
            [LAUF, KANDIDATEN, Feld("beste", "Sonst die besten", "zahl", 1, "", minimum=0, maximum=10),
             Feld("winkel", "Winkel (leer = wie im Lauf)", "text", "0",
                  "Für den Netzvergleich reicht meist 0 Grad - das ist etwa fünfmal schneller."),
             Feld("rezepte", "Eigene Rezepte (Ordner, leer = Standard)", "ordner", ""),
             PARALLEL, BEWERTUNG],
            lambda w: _befehl_hpc_test(w, "N1"),
            ergebnis=lambda w: (_lauf(w).lauf / ht.ORDNER / "N1") if isinstance(w.get("lauf"), Lauf) else None,
            rechnungen=lambda w: _rechnungen_hpc_test(w, "N1")),
        Aufgabe(
            "mehrfach", "Mehrfachbewertung: Höhen und Winkel", "Rechnen",
            "Rechnet die besten Flügel eines Laufs auf mehreren Bodenabständen und Winkeln und "
            "schätzt den Bremsfall (5 mm tiefer, +1 Grad). Ergebnis: Tabelle Höhe × Winkel und "
            "Kurvenbilder je Flügel im Ordner 04_Hoehenvergleich des Laufs.",
            [LAUF,
             Feld("anzahl", "Wie viele beste Flügel", "zahl", 4, "", minimum=1, maximum=20),
             Feld("kandidaten", "Oder genau diese Flügel", "text", "", KANDIDATEN.hilfe),
             Feld("hoehen", "Höhen in mm (tiefster Punkt)", "text", dh.HOEHEN_STANDARD),
             Feld("winkel", "Winkel", "text", dh.WINKEL_STANDARD,
                  "Kommagetrennt, muss 0 enthalten. 'lauf' = wie im Lauf, 'kipp' = je Flügel nur 0, "
                  "Laufwinkel und Bremswinkel (etwa viermal schneller)."),
             Feld("hoehe_je_winkel", "Höhe je Winkel", "auswahl", "tiefster_punkt", "",
                  auswahl=[("tiefster_punkt", "tiefster Punkt bleibt auf der Höhe"),
                           ("nase", "Drehung um die Nase")]),
             Feld("kipppunkt", "Kipppunkt mit auswerten", "schalter", False,
                  "Zurzeit aus (Marco 23.11.) - nur bei Bedarf einschalten."),
             PARALLEL, BEWERTUNG],
            _befehl_hoehen,
            ergebnis=lambda w: (_lauf(w).lauf / dh.ORDNER) if isinstance(w.get("lauf"), Lauf) else None,
            rechnungen=_rechnungen_hoehen),
        Aufgabe(
            "unruhe", "Unruhe nachrechnen", "Auswerten (ohne Star-CCM+)",
            "Teilt die Winkel eines fertigen Laufs neu in ruhig / periodisch / driftend ein (V4) - "
            "aus den gespeicherten Verläufen, ohne neue Rechnung. Dauert Sekunden bis Minuten.",
            [LAUF],
            lambda w: ["tools/unruhe_nachrechnen.py", str(_lauf(w).lauf)],
            ergebnis=lambda w: _lauf(w).lauf if isinstance(w.get("lauf"), Lauf) else None,
            star=False),
        Aufgabe(
            "stufe2", "Stufe 2 anlegen (Form fest, Lage neu)", "Auswerten (ohne Star-CCM+)",
            "Legt aus einem fertigen Lauf ein neues Projekt an: die Formen der gewählten Flügel "
            "bleiben fest, nur Lage, Winkel und Sehnen werden neu optimiert (V7). Gerechnet wird "
            "noch nichts - das Projekt erscheint danach im Reiter 'Neuer Lauf'.",
            [LAUF,
             Feld("anzahl", "Wie viele Formen", "zahl", 5, "über die Pareto-Reihe verteilt",
                  minimum=1, maximum=20),
             Feld("kandidaten", "Oder genau diese Flügel", "text", "", KANDIDATEN.hilfe),
             Feld("name", "Name des neuen Projekts (leer = <Lauf>_Stufe2)", "text", ""),
             Feld("population", "Startgeneration", "zahl", 16, "", minimum=4, maximum=200),
             Feld("kinder", "Kinder je Generation", "zahl", 8, "", minimum=2, maximum=200),
             Feld("generationen", "Generationen", "zahl", 8, "", minimum=1, maximum=200),
             Feld("seed", "Zufallszahl (Seed)", "zahl", 42, "", minimum=0, maximum=99999),
             Feld("bodenabstand", "Bodenabstand mm (0 = wie im Lauf)", "zahl", 0, "",
                  minimum=0, maximum=150)],
            _befehl_stufe2, ergebnis=_ziel_stufe2, star=False),
        Aufgabe(
            "hpc_einrichten", "HPC einrichten", "HPC",
            "Öffnet das schwarze Fenster von HPC_einrichten.bat: SSH-Schlüssel, Slurm oder 'ohne "
            "Slurm', Rechenknoten, Star-CCM+ auf dem HPC, Testfall, Umschalten lokal/HPC. Das "
            "Fenster stellt Fragen - dort antworten. Nur im Uni-Netz oder mit VPN.",
            [], lambda w: [], interaktiv=True, bat="HPC_einrichten.bat"),
    ]


_CACHE: list[Aufgabe] | None = None


def aufgaben() -> list[Aufgabe]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _aufgaben()
    return _CACHE


def aufgabe(schluessel: str) -> Aufgabe:
    for a in aufgaben():
        if a.schluessel == schluessel:
            return a
    raise KeyError(schluessel)


def fehlt(a: Aufgabe, werte: dict) -> list[str]:
    """Was fehlt, bevor man starten kann? (leer = startbereit)"""
    meldungen = []
    if any(f.art == "lauf" for f in a.felder) and not isinstance(werte.get("lauf"), Lauf):
        meldungen.append("Bitte einen Lauf wählen.")
    if a.schluessel == "hpc_test" and werte.get("test") == "B4" and not str(werte.get("basis", "")).strip() \
            and werte.get("bewertung") != "panel":
        meldungen.append("B4 braucht eine Basis-Kopie mit URANS (Feld 'Andere Basis-Sim').")
    if str(werte.get("rezepte", "")).strip() and not Path(str(werte["rezepte"]).strip()).is_dir():
        meldungen.append("Der Rezept-Ordner existiert nicht.")
    if str(werte.get("basis", "")).strip() and not Path(str(werte["basis"]).strip()).is_file():
        meldungen.append("Die Basis-Sim-Datei existiert nicht.")
    return meldungen


# ----------------------------------------------------------------------
# Starten, beobachten, anhalten
# ----------------------------------------------------------------------

@dataclass
class Auftrag:
    ordner: Path

    @property
    def daten(self) -> dict:
        try:
            return json.loads((self.ordner / AUFTRAG).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    @property
    def zustand(self) -> dict:
        try:
            return json.loads((self.ordner / ZUSTAND).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def protokoll(self, zeichen: int = 20_000) -> str:
        """Ende des Protokolls (und was die Startdatei vorher gemeldet hat)."""
        teile = []
        for name in (STARTPROTOKOLL, PROTOKOLL):
            d = self.ordner / name
            try:
                with d.open("rb") as f:
                    f.seek(0, 2)
                    groesse = f.tell()
                    f.seek(max(0, groesse - zeichen))
                    roh = f.read()
            except OSError:
                continue
            for kod in ("utf-8", "cp1252", "cp850"):
                try:
                    teile.append(roh.decode(kod))
                    break
                except UnicodeDecodeError:
                    continue
        return "\n".join(t for t in teile if t.strip())

    @property
    def titel(self) -> str:
        return str(self.daten.get("titel") or self.ordner.name)

    def status(self, jetzt: float | None = None) -> str:
        """wartet, laeuft, fertig, fehler, angehalten, abgebrochen"""
        z = self.zustand
        if not z:
            # Noch kein Python gestartet: Startdatei laeuft noch - oder ist gescheitert
            erstellt = float(self.daten.get("erstellt") or 0)
            if (jetzt or time.time()) - erstellt > 180 and (self.ordner / STARTPROTOKOLL).exists():
                return "fehler"
            return "wartet"
        if z.get("zustand") == "laeuft" and not _pid_lebt(z.get("pid")):
            return "abgebrochen"
        return str(z.get("zustand") or "wartet")

    def dauer_text(self, jetzt: float | None = None) -> str:
        z = self.zustand
        if not z.get("start"):
            return ""
        ende = z.get("ende") or (jetzt or time.time())
        s = max(0, int(float(ende) - float(z["start"])))
        return f"{s // 3600} h {s % 3600 // 60:02d} min" if s >= 3600 else f"{s // 60} min {s % 60:02d} s"


def _pid_lebt(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.name == "nt":
        try:
            aus = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True,
                                 timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            return True                      # unbekannt: lieber "laeuft" zeigen
        return str(pid).encode() in aus
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                     # Zombie (beendet, noch nicht abgeholt)?
        with open(f"/proc/{pid}/stat", encoding="ascii") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return True


def auftraege(anzahl: int = 30) -> list[Auftrag]:
    """Die letzten Auftraege, neueste zuerst."""
    try:
        ordner = [d for d in auftraege_ordner().iterdir() if (d / AUFTRAG).exists()]
    except OSError:
        return []
    ordner.sort(key=lambda d: d.name, reverse=True)
    return [Auftrag(d) for d in ordner[:anzahl]]


def auftrag_anlegen(a: Aufgabe, werte: dict, *, sim: str = "", kerne: int = 0) -> Auftrag:
    stempel = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    ordner = auftraege_ordner() / f"{stempel}_{a.schluessel}"
    ordner.mkdir(parents=True, exist_ok=False)
    ziel = a.ergebnis(werte)
    lauf = werte.get("lauf")
    titel = a.titel
    if a.schluessel == "hpc_test":
        titel = f"Test {werte.get('test')}"
    if isinstance(lauf, Lauf):
        titel += f" · {lauf.projekt.name}"
    daten = {"aufgabe": a.schluessel, "titel": titel, "befehl": a.befehl(werte),
             "ergebnis": str(ziel) if ziel else "", "star": a.star, "sim": sim, "kerne": int(kerne),
             "erstellt": time.time(),
             "werte": {k: (str(v.lauf) if isinstance(v, Lauf) else v) for k, v in werte.items()}}
    (ordner / AUFTRAG).write_text(json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return Auftrag(ordner)


def fenstertitel(auftrag: Auftrag) -> str:
    return f"{FENSTER} {auftrag.ordner.name}"


def starten(a: Aufgabe, werte: dict, *, testlauf: Path | None = None, sim: str = "",
            kerne: int = 0) -> Auftrag | None:
    """Aufgabe starten. Gibt den Auftrag zurueck (None bei interaktiven
    Aufgaben, die nur ein Fenster oeffnen)."""
    if a.interaktiv:
        if os.name != "nt" or testlauf is None:
            raise RuntimeError("Geht nur unter Windows, mit dem AeroTool aus AeroTool_starten.bat.")
        bat = Path(testlauf) / a.bat
        if not bat.exists():
            raise RuntimeError(f"{a.bat} fehlt in {testlauf}.")
        subprocess.Popen(f'start "{a.titel}" cmd /c ""{bat}""', shell=True, cwd=str(testlauf))
        return None
    probleme = fehlt(a, werte)
    if probleme:
        raise ValueError(" ".join(probleme))
    echte_rechnung = a.star and werte.get("bewertung") != "panel"
    if echte_rechnung and os.name != "nt" and not os.environ.get("FSE_AUFGABE_OHNE_BAT"):
        raise RuntimeError("Rechnungen mit Star-CCM+ gehen nur unter Windows (Sim-PC, Uni-PC).")
    # Startdatei VOR dem Anlegen pruefen - sonst bleibt ein leerer Auftrag in der Liste
    if echte_rechnung and os.name == "nt" and (testlauf is None or not (Path(testlauf) / START_BAT).exists()):
        raise RuntimeError(f"{START_BAT} fehlt in 04_Testlauf_ML - die neue Startdatei (25.11.2026) "
                           "dorthin legen bzw. das AeroTool ueber AeroTool_starten.bat oeffnen.")
    auftrag = auftrag_anlegen(a, werte, sim=sim, kerne=kerne)
    if echte_rechnung and os.name == "nt":
        bat = Path(testlauf) / START_BAT
        befehl = (f'start "{fenstertitel(auftrag)}" /min cmd /c ""{bat}" "{auftrag.ordner / AUFTRAG}" '
                  f'"{WURZEL}" "{sim}" {int(kerne) if kerne else ""}"')
        subprocess.Popen(befehl, shell=True, cwd=str(testlauf))
    else:
        _direkt(auftrag)
    return auftrag


def _direkt(auftrag: Auftrag) -> subprocess.Popen:
    """tools/aufgabe.py ohne Startdatei, ohne Fenster, vom AeroTool geloest."""
    befehl = [sys.executable, str(WURZEL / "tools" / "aufgabe.py"), str(auftrag.ordner / AUFTRAG)]
    if os.name == "nt":
        flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        # pythonw.exe statt python.exe, damit kein Fenster aufblitzt
        exe = Path(sys.executable)
        if exe.name.lower() == "python.exe" and (exe.parent / "pythonw.exe").exists():
            befehl[0] = str(exe.parent / "pythonw.exe")
        return subprocess.Popen(befehl, cwd=str(WURZEL), creationflags=flags,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True)
    return subprocess.Popen(befehl, cwd=str(WURZEL), start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def anhalten(auftrag: Auftrag) -> str:
    """Aufgabe samt allem, was sie gestartet hat (Star-CCM+), beenden."""
    z = auftrag.zustand
    pid = z.get("pid")
    text = ""
    if pid and _pid_lebt(pid):
        if os.name == "nt":
            aus = subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True,
                                 timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            text = (aus.stdout or aus.stderr or b"").decode("cp850", errors="replace").strip()
        else:
            try:
                os.killpg(os.getpgid(int(pid)), signal.SIGTERM)
                time.sleep(1.0)
                if _pid_lebt(pid):
                    os.killpg(os.getpgid(int(pid)), signal.SIGKILL)
                text = "beendet"
            except (ProcessLookupError, PermissionError) as fehler:
                text = str(fehler)
    elif os.name == "nt":
        # Startdatei laeuft noch (Python noch nicht gestartet): ihr Fenster schliessen
        aus = subprocess.run(["taskkill", "/FI", f"WINDOWTITLE eq {fenstertitel(auftrag)}*", "/T", "/F"],
                             capture_output=True, timeout=60,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (aus.stdout or aus.stderr or b"").decode("cp850", errors="replace").strip()
    neu = dict(z)
    neu.update({"zustand": "angehalten", "ende": time.time()})
    (auftrag.ordner / ZUSTAND).write_text(json.dumps(neu, indent=2) + "\n", encoding="utf-8")
    return text or "angehalten"


def oeffnen(pfad: Path) -> None:
    """Ordner im Explorer oeffnen (nur Windows; sonst nichts)."""
    if os.environ.get("FSE_AEROTOOL_PRUEFUNG"):
        return
    if os.name == "nt" and Path(pfad).exists():
        os.startfile(str(pfad))              # noqa: S606
