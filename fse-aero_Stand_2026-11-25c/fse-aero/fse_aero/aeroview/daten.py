"""
Liest einen Studienlauf fuer die Ansicht - ohne Qt, ohne CAD-Kern.

Ein Lauf ist ein Ordner mit lauf.json und gen_XXX/kandidat_YY/. Das kann
der lokale Laufordner sein (laeufe/<name>) oder seine Kopie in der Ablage
(03_Simulation/03_Studien/<datum>_<name>). Lokal liegen nach dem Ablegen
nur die kleinen Dateien; die Bilder stehen dann in der Ablage, ABGELEGT.txt
sagt wo. Die Ansicht schaut in beiden Ordnern nach.

Seit 19.11.2026 versteht die Ansicht auch Laeufe aus Phis Framework
(dd_framework, Ordner <Datum>_Optimization): 02_Prozessdateien/01_Varianten/
OPT_G003_CHILD_0001/ mit ERGEBNIS.txt, Bilder/ und Daten/; Zulaessigkeit,
C_D und Verstoss kommen aus 03_Ergebnisse/evaluations.csv.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

GENE_JE_ELEMENT = 17          # wie optimize.GENE_JE_ELEMENT
OVERLAP_PLATZ = 15            # Platz im Element-Block (siehe optimize.Erbgut)

# Welche Bildgroessen es gibt, in dieser Reihenfolge (Pfeil hoch/runter).
BILDGROESSEN = ["Velocity", "CpT", "Cp-Verlauf", "Netz", "Geometrie", "Netzdetails", "Residuen", "Wand"]
NETZDETAILS = ["netz_gesamt", "netz_nase", "netz_hinterkante", "netz_spalt_2_nah",
               "netz_spalt_2", "netz_spalt_3_nah", "netz_spalt_3", "netz_spalt_4_nah",
               "netz_spalt_4"]

DD_VARIANTEN = ("02_Prozessdateien", "01_Varianten")
_DD_NAME = re.compile(r"^OPT_G(?P<g>\d+)_(?P<art>[A-Z]+)_(?P<n>\d+)$")


def ist_dd_lauf(ordner: Path) -> bool:
    """Ein Lauf aus Phis Framework (<Datum>_Optimization)?"""
    try:
        return Path(ordner, *DD_VARIANTEN).is_dir()
    except OSError:
        return False


_WINKELORDNER = re.compile(r"^AoA_(?P<w>[+-]?\d+(?:\.\d+)?)$", re.IGNORECASE)
BILDER_ORDNER = "Bilder"


def winkel_schluessel(winkel) -> str:
    """Einheitlicher Schluessel fuer einen Anstellwinkel: -1 -> '-1.0', 0 -> '+0.0'."""
    try:
        w = float(winkel)
    except (TypeError, ValueError):
        return str(winkel)
    if abs(w) < 0.05:
        w = 0.0
    return f"{w:+.1f}"


_BILD = re.compile(r"^bild_(?P<groesse>[A-Za-z0-9]+)_(?P<kette>[A-Za-z0-9]+?)"
                   r"(?:_(?P<ansicht>nah|nachlauf))?\.png$", re.IGNORECASE)


def _winkelbilder(ordner: Path):
    """Bilder/<Groesse>/AoA_<Winkel>/<nah|nachlauf>.(jpg|png) - Makro V21."""
    wurzel = ordner / BILDER_ORDNER
    try:
        groessen = sorted(p for p in wurzel.iterdir() if p.is_dir())
    except OSError:
        return
    for g in groessen:
        try:
            winkelordner = sorted(p for p in g.iterdir() if p.is_dir())
        except OSError:
            continue
        for w in winkelordner:
            m = _WINKELORDNER.match(w.name)
            if not m:
                continue
            for ansicht in ("nah", "nachlauf"):
                for endung in (".jpg", ".png"):
                    d = w / (ansicht + endung)
                    if d.exists():
                        yield Bild(g.name, ansicht, winkel_schluessel(m.group("w")), d)
                        break


def zahl(text):
    """'1.23' -> 1.23, sonst der Text (wie schleife.lies_ergebnis)."""
    if isinstance(text, (int, float)):
        return text
    try:
        return float(text)
    except (TypeError, ValueError):
        return text


def schluessel_werte(datei: Path) -> dict:
    """key = value - Zeilen einer Textdatei (ERGEBNIS.txt, Uebersicht)."""
    werte = {}
    try:
        zeilen = Path(datei).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return werte
    for zeile in zeilen:
        zeile = zeile.split("#", 1)[0].strip()
        if "=" not in zeile:
            continue
        name, wert = zeile.split("=", 1)
        werte[name.strip()] = zahl(wert.strip())
    return werte


def _csv(datei: Path, trenner=";") -> list[dict]:
    try:
        with open(datei, encoding="utf-8-sig", newline="") as f:
            return [{k: zahl(v) for k, v in z.items()} for z in csv.DictReader(f, delimiter=trenner)]
    except OSError:
        return []


@dataclass
class Element:
    name: str
    sehne_mm: float | None = None
    winkel_grad: float | None = None
    dicke_prozent: float | None = None
    woelbung_prozent: float | None = None
    overlap_mm: float | None = None
    spalt_mm: float | None = None        # Spalt zum VORHERIGEN Element


@dataclass
class Bild:
    groesse: str           # Velocity, CpT, Netz, Geometrie, Netzdetails
    ansicht: str           # nah, nachlauf, oder Name des Netzdetails
    winkel: str            # winkel_schluessel(): "+0.0", "-2.0", ... (alte Ketten-Bilder: "AOA_01")
    pfad: Path


@dataclass
class Variante:
    kennung: str
    generation: int
    nummer: int
    ordner: Path
    bildordner: Path | None = None
    werte: dict = field(default_factory=dict)
    winkel: list[dict] = field(default_factory=list)       # sweep.csv
    elemente: list[Element] = field(default_factory=list)
    stamm: dict = field(default_factory=dict)              # Zeile aus stammbaum.csv
    herkunft: str = ""
    platz: int | None = None

    # -- Kennwerte -----------------------------------------------------
    @property
    def gerechnet(self) -> bool:
        return str(self.werte.get("status", "")).lower() == "ok"

    @property
    def abtrieb(self) -> float | None:
        w = self.werte.get("sweep_abtrieb_nutzbar", self.werte.get("abtrieb"))
        return w if isinstance(w, float) else None

    @property
    def widerstand(self) -> float | None:
        w = self.werte.get("widerstand")
        return w if isinstance(w, float) else None

    @property
    def laenge_mm(self) -> float | None:
        """Gesamtlaenge des Fluegels (aus ERGEBNIS.txt, bei alten Laeufen aus
        Uebersicht und Punktdateien nachgemessen)."""
        w = self.werte.get("gesamtlaenge_mm")
        if isinstance(w, float):
            return w
        if "_laenge" not in self.__dict__:
            self.__dict__["_laenge"] = None
            try:
                from .. import kern
                for o in (self.ordner / "Daten", self.ordner):
                    if o.is_dir():
                        try:
                            konturen, _ = kern.konturen_aus_ordner(o)
                        except Exception:       # noqa: BLE001 - dann eben ohne
                            continue
                        import numpy as _np
                        self.__dict__["_laenge"] = float(_np.ptp(_np.vstack(
                            [k for k, _j, _s in konturen])[:, 0]))
                        break
            except Exception:                   # noqa: BLE001
                pass
        return self.__dict__["_laenge"]

    @property
    def abtrieb_sehne(self) -> float | None:
        """c_l bezogen auf die Gesamtlaenge statt auf 1 m^2 (Literaturvergleich)."""
        w = self.werte.get("abtrieb_sehne")
        if isinstance(w, float):
            return w
        a, l = self.abtrieb, self.laenge_mm
        return a / (l / 1000.0) if a is not None and l else None

    @property
    def gleitzahl(self) -> float | None:
        a, w = self.werte.get("abtrieb"), self.widerstand
        return a / w if isinstance(a, float) and w else None

    @property
    def ziel(self) -> float | None:
        w = self.werte.get("sweep_ziel_abtrieb")
        return w if isinstance(w, float) else None

    @property
    def winkel_nutzbar(self) -> bool | None:
        """Gibt es einen ruhigen Winkel mit Abstand zur Abloesung (Phis Regel)?
        False: der Abtrieb stammt aus einer unruhigen Rechnung (seit 22.11.2026
        immer unzulaessig - auch in alten Laeufen so angezeigt)."""
        w = str(self.werte.get("sweep_winkel_nutzbar", "")).lower()
        if w in ("ja", "nein"):
            return w == "ja"
        h = self.werte.get("sweep_hinweise")
        if isinstance(h, str):
            return "kein Winkel nutzbar" not in h
        return None

    @property
    def zulaessig(self) -> bool | None:
        if self.winkel_nutzbar is False:
            return False
        z = str(self.stamm.get("zulaessig", "")).lower()
        if z in ("ja", "nein"):
            return z == "ja"
        if self.ziel is not None and self.abtrieb is not None:
            return self.abtrieb >= self.ziel
        return None

    @property
    def uebernommen_von(self) -> str:
        return str(self.werte.get("uebernommen_von", "") or "")

    @property
    def guete(self) -> float | None:
        g = self.stamm.get("guete")
        return g if isinstance(g, float) else None

    # -- Bilder ----------------------------------------------------------
    def bilder(self) -> list[Bild]:
        """Alle Bilder der Variante. Seit Makro V21 je Winkel in
        Bilder/<Groesse>/AoA_<Winkel>/nah.jpg (Phis Ordnerstruktur); die Bilder
        der Vorlage (bild_<Groesse>_Master_nah.png) zaehlen als 0 Grad, wenn es
        dort kein neues gibt."""
        null = winkel_schluessel(0.0)
        for ordner in [o for o in (self.bildordner, self.ordner) if o]:
            ergebnis = list(_winkelbilder(Path(ordner)))
            neu = {(b.groesse, b.ansicht, b.winkel) for b in ergebnis}
            try:
                dateien = sorted(Path(ordner).glob("*.png"))
                # [V22] Nahaufnahmen des Netzes in Bilder/Netzdetails/
                dateien += sorted((Path(ordner) / BILDER_ORDNER / "Netzdetails").glob("netz_*.png"))
            except OSError:
                dateien = []
            # [V24] Wandwerte je Winkel (Tabelle, das AeroTool zeichnet sie selbst)
            ergebnis += self._wandbilder(Path(ordner))
            # [V23] Residuen (ein Bild fuer alle Winkel, Wunsch Phi 19.11.2026)
            try:
                for d in sorted((Path(ordner) / BILDER_ORDNER / "Residuen").glob("*.png")):
                    ergebnis.append(Bild("Residuen", "nah", null, d))
            except OSError:
                pass
            for d in dateien:
                m = _BILD.match(d.name)
                if m:
                    kette = m.group("kette")
                    winkel = null if kette.lower() == "master" else kette
                    b = Bild(m.group("groesse"), m.group("ansicht") or "nah", winkel, d)
                    if (b.groesse, b.ansicht, b.winkel) not in neu:
                        ergebnis.append(b)
                elif d.stem.lower() in NETZDETAILS:
                    ergebnis.append(Bild("Netzdetails", d.stem, null, d))
            if ergebnis:
                return ergebnis
        return []

    def _wandbilder(self, ordner: Path) -> list[Bild]:
        """[V24] wand_AOA_k.csv je Winkel als "Bild" der Groesse "Wand" (die
        Grafik zeichnet das AeroTool). wand.csv der Vorlage nur ohne Sweep."""
        from .. import wand as wand_modul
        gefunden = wand_modul.dateien(ordner)
        bilder = []
        for kette, datei in gefunden.items():
            if kette == "master":
                if len(gefunden) > 1:
                    continue
                schl = winkel_schluessel(0.0)
            else:
                k = int(kette.split("_")[1])
                w = self.winkel[k - 1].get("winkel_grad") if 0 < k <= len(self.winkel) else None
                schl = winkel_schluessel(w) if isinstance(w, float) else kette
            bilder.append(Bild("Wand", "uebersicht", schl, datei))
            # Cp-Verlauf: das Bild schreibt die Werkstatt seit 21.11.2026 selbst
            # (Bilder/Cp-Verlauf). Fuer aeltere V24-Rechnungen zeichnet das AeroTool
            # es aus der Wandtabelle - dieser Eintrag steht hinter den fertigen Bildern.
            bilder.append(Bild("Cp-Verlauf", "nah", schl, datei))
        return bilder

    def verlauf(self, groesse: str, kette: str) -> tuple[list[float], list[float]]:
        """Cl/Cd ueber die Iterationen, z. B. ('cl', 'AOA_01')."""
        for ordner in [o for o in (self.bildordner, self.ordner) if o]:
            datei = Path(ordner) / f"verlauf_{groesse}_{kette}.csv"
            if not datei.exists():
                # seit 19.11.2026 raeumt die Werkstatt Hilfsdateien nach Daten/
                datei = Path(ordner) / "Daten" / f"verlauf_{groesse}_{kette}.csv"
            if not datei.exists():
                continue
            xs, ys = [], []
            try:
                with open(datei, encoding="utf-8-sig", newline="") as f:
                    for zeile in csv.reader(f):
                        try:
                            xs.append(float(zeile[0]))
                            ys.append(float(zeile[1]))
                        except (ValueError, IndexError):
                            continue
            except OSError:
                continue
            return xs, ys
        return [], []


class Lauf:
    """Ein Studienlauf: Generationen und ihre Varianten."""

    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)
        self.dd = ist_dd_lauf(self.ordner)
        try:
            self.zustand = json.loads((self.ordner / "lauf.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.zustand = {}
        self.konfiguration = self.zustand.get("konfiguration", {})
        self.namen = list(self.zustand.get("namen", []))
        self.stammbaum = {str(z.get("kennung")): z for z in _csv(self.ordner / "stammbaum.csv")}
        self.varianten: list[Variante] = []
        if self.dd:
            self._dd_einlesen()
        else:
            self._einlesen()
        self._rang_setzen()

    @property
    def name(self) -> str:
        if self.dd:
            return f"{self.ordner.parent.name} / {self.ordner.name}"
        return self.ordner.name

    @property
    def generationen(self) -> list[int]:
        return sorted({v.generation for v in self.varianten})

    def ergebnisbilder(self) -> list[Path]:
        """Bilder, die Phis Framework am Ende ablegt (03_Ergebnisse/*.png,
        z. B. Convergence.png)."""
        try:
            return sorted((self.ordner / "03_Ergebnisse").glob("*.png"))
        except OSError:
            return []

    def in_generation(self, g: int | None) -> list[Variante]:
        return [v for v in self.varianten if g is None or v.generation == g]

    @property
    def ziel(self) -> float | None:
        z = self.konfiguration.get("sweep_ziel_abtrieb")
        if isinstance(z, (int, float)):
            return float(z)
        # Phis Framework: das Ziel steht in jeder ERGEBNIS.txt
        for v in self.varianten:
            if v.ziel is not None:
                return v.ziel
        return None

    @property
    def overlap_absolut(self) -> bool:
        # Phis Framework rechnet seit dem ersten Lauf mit Overlap in mm
        return self.dd or "overlap_von_mm" in self.konfiguration

    def _einlesen(self) -> None:
        for gordner in sorted(self.ordner.glob("gen_[0-9][0-9][0-9]")):
            g = int(gordner.name[4:])
            for kordner in sorted(gordner.glob("kandidat_[0-9][0-9]")):
                n = int(kordner.name[9:])
                v = Variante(kennung=f"G{g:02d}-K{n:02d}", generation=g, nummer=n,
                             ordner=kordner)
                v.werte = schluessel_werte(kordner / "ERGEBNIS.txt")
                v.winkel = _csv(kordner / "sweep.csv")
                v.stamm = self.stammbaum.get(v.kennung, {})
                v.bildordner = self._bildordner(kordner)
                try:
                    v.herkunft = (kordner / "herkunft.txt").read_text(encoding="utf-8",
                                                                      errors="replace")
                except OSError:
                    v.herkunft = ""
                v.elemente = self._elemente(kordner)
                self.varianten.append(v)

    def _dd_einlesen(self) -> None:
        """Lauf aus Phis Framework: OPT_G<ggg>_<INITIAL|CHILD>_<nnnn>."""
        bewertung = {}
        for z in _csv(self.ordner / "03_Ergebnisse" / "evaluations.csv"):
            bewertung[str(z.get("candidate_id", ""))] = z
        try:
            ordner = sorted(Path(self.ordner, *DD_VARIANTEN).iterdir())
        except OSError:
            ordner = []
        for kordner in ordner:
            m = _DD_NAME.match(kordner.name)
            if not m or not kordner.is_dir():
                continue
            g, n = int(m.group("g")), int(m.group("n"))
            v = Variante(kennung=f"G{g:02d}-K{n:02d}", generation=g, nummer=n, ordner=kordner)
            v.werte = schluessel_werte(kordner / "ERGEBNIS.txt")
            daten_ordner = kordner / "Daten"
            v.winkel = _csv(daten_ordner / "sweep.csv") or _csv(kordner / "sweep.csv")
            z = bewertung.get(kordner.name, {})
            stamm = {"dd_name": kordner.name}
            machbar = str(z.get("feasible", "")).strip().lower()
            if machbar in ("true", "false"):
                stamm["zulaessig"] = "ja" if machbar == "true" else "nein"
            cd = z.get("C_D")
            if isinstance(cd, float) and cd < 0.99:      # 1.0 = Platzhalter "unbaubar"
                stamm["guete"] = -cd                         # kleiner Widerstand = besser
            verstoss = z.get("total_constraint_violation")
            if isinstance(verstoss, float):
                stamm["verstoss"] = verstoss
            v.stamm = stamm
            zeilen = [f"{kordner.name}  (Quelle: {z.get('source', '-')}, "
                      f"Status: {z.get('status', '-')})"]
            if isinstance(verstoss, float):
                def _z(x):
                    return f"{x:.3f}" if isinstance(x, float) else "-"
                zeilen.append(f"Verstoss gesamt: {verstoss:.3f}  "
                              f"(Abtrieb {_z(z.get('constraint_Abtrieb_violation'))}, "
                              f"Baubar {_z(z.get('constraint_Baubar_violation'))})")
            try:
                fehler = (kordner / "FEHLER.txt").read_text(encoding="utf-8", errors="replace")
                zeilen.append("FEHLER: " + fehler.strip())
            except OSError:
                pass
            v.herkunft = "\n".join(zeilen)
            v.elemente = self._elemente(daten_ordner if daten_ordner.is_dir() else kordner)
            self.varianten.append(v)

    def _rang_setzen(self) -> None:
        # Wie die Schleife (Deb): zulaessige nach Guete, unzulaessige nach Verstoss.
        def rang(v: Variante):
            if v.zulaessig:
                return (0, -(v.guete or 0.0), 0.0)
            verstoss = v.stamm.get("verstoss", v.werte.get("sweep_zielverstoss"))
            verstoss = verstoss if isinstance(verstoss, float) else float("inf")
            return (1, verstoss, -(v.guete or 0.0))
        rangfolge = sorted((v for v in self.varianten if v.gerechnet and not v.uebernommen_von),
                           key=rang)
        for i, v in enumerate(rangfolge, start=1):
            v.platz = i

    def _bildordner(self, kordner: Path) -> Path | None:
        merker = kordner / "ABGELEGT.txt"
        if merker.exists():
            try:
                ziel = Path(merker.read_text(encoding="utf-8").strip())
                if ziel.exists():
                    return ziel
            except OSError:
                pass
        return None

    def _elemente(self, kordner: Path) -> list[Element]:
        uebersicht = next(iter(sorted(kordner.glob("gen_*_kandidat_*.txt"))), None)
        u = schluessel_werte(uebersicht) if uebersicht else {}
        anzahl = int(u.get("anzahl_elemente", len(self.namen) or 0) or 0)
        erbgut = []
        try:
            erbgut = json.loads((kordner / "erbgut.json").read_text(encoding="utf-8"))["erbgut"]
        except (OSError, ValueError, KeyError):
            pass
        elemente = []
        for i in range(1, anzahl + 1):
            e = Element(name=str(u.get(f"element_{i}_name", f"Element {i}")))
            for feld, schluessel in (("sehne_mm", "sehne_mm"), ("winkel_grad", "winkel_grad"),
                                     ("dicke_prozent", "dicke_prozent"),
                                     ("woelbung_prozent", "woelbung_prozent")):
                w = u.get(f"element_{i}_{schluessel}")
                setattr(e, feld, w if isinstance(w, float) else None)
            if i > 1:
                s = u.get(f"spalt_{i - 1}_{i}_mm")
                e.spalt_mm = s if isinstance(s, float) else None
                platz = (i - 1) * GENE_JE_ELEMENT + OVERLAP_PLATZ
                if self.overlap_absolut and len(erbgut) > platz:
                    e.overlap_mm = float(erbgut[platz])
            elemente.append(e)
        return elemente


def fingerabdruck(ordner: Path) -> tuple:
    """Billiger Stand eines Laufs zum Erkennen von Aenderungen (Neu laden):
    Zeitstempel der Uebersichtsdateien und welche Varianten schon ein
    ERGEBNIS.txt oder FEHLER.txt haben. Liest keine Inhalte."""
    ordner = Path(ordner)
    teile = []
    for d in (ordner / "lauf.json", ordner / "stammbaum.csv",
              ordner / "03_Ergebnisse" / "evaluations.csv"):
        try:
            st = d.stat()
            teile.append((d.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    if ist_dd_lauf(ordner):
        kordner = Path(ordner, *DD_VARIANTEN).glob("OPT_G*")
    else:
        kordner = ordner.glob("gen_[0-9][0-9][0-9]/kandidat_[0-9][0-9]")
    try:
        for k in sorted(kordner):
            teile.append((k.name, (k / "ERGEBNIS.txt").exists(), (k / "FEHLER.txt").exists()))
    except OSError:
        pass
    return tuple(teile)


def laeufe_finden(wurzeln: list[Path]) -> list[Path]:
    """Alle Laufordner (mit lauf.json) direkt unter den Wurzeln, neueste zuerst.
    Laeufe aus Phis Framework (<Datum>_Optimization) auch eine Ebene tiefer,
    also <Wurzel>/<Projekt>/<Datum>_Optimization."""
    gefunden = []
    for w in wurzeln:
        try:
            for o in Path(w).iterdir():
                if (o / "lauf.json").exists() or ist_dd_lauf(o):
                    gefunden.append(o)
                elif o.is_dir():
                    try:
                        gefunden += [u for u in o.iterdir()
                                     if u.name.endswith("_Optimization") and ist_dd_lauf(u)]
                    except OSError:
                        pass
        except OSError:
            continue
    # Ein lokaler Lauf und seine Kopie in der Ablage (JJJJ-MM-TT_name): nur einmal
    # zeigen, und zwar den lokalen - er findet die Bilder ueber ABGELEGT.txt trotzdem.
    def kern(o):
        return o.name.split("_", 1)[1] if re.match(r"^\d{4}-\d{2}-\d{2}_", o.name) else o.name
    beste = {}
    for o in gefunden:
        alt = beste.get(kern(o))
        if alt is None or (kern(alt) != alt.name and kern(o) == o.name):
            beste[kern(o)] = o
    return sorted(beste.values(), key=lambda o: o.stat().st_mtime, reverse=True)


# ----------------------------------------------------------------------
# Profilumrisse (fuer "Profile uebereinander" im Vergleich, 19.11.2026)
# ----------------------------------------------------------------------

_PROFILE: dict[str, list | None] = {}


def _erbgut_datei(v: Variante) -> Path | None:
    for o in [o for o in (v.ordner, v.bildordner) if o]:
        for d in (Path(o) / "erbgut.json", Path(o) / "Daten" / "erbgut.json"):
            if d.exists():
                return d
    return None


def _aufbau_des_laufs(ordner: Path) -> tuple[dict, int, list[str], str] | None:
    """(Konfiguration, Hauptelement, Elementnamen, DNA-Pfad) des Laufs, zu dem
    ein Varianten-/Kandidatenordner gehoert: aufbau.json (Phis Framework,
    liegt im Projektordner) oder lauf.json (eigene Schleife)."""
    for o in [ordner, *ordner.parents][:6]:
        a = o / "aufbau.json"
        if a.exists():
            d = json.loads(a.read_text(encoding="utf-8"))
            return (d.get("konfiguration", {}), int(d.get("hauptelement", 0)),
                    list(d.get("namen_elemente", [])), str(d.get("dna", "")))
        lj = o / "lauf.json"
        if lj.exists():
            d = json.loads(lj.read_text(encoding="utf-8"))
            return (d.get("konfiguration", {}), int(d.get("hauptelement", 0)),
                    list(d.get("namen", [])), "")
    return None


def profil(v: Variante) -> list | None:
    """Die Umrisse der Elemente (Liste von (N, 2)-Arrays in mm, Baulage ohne
    Anstellwinkel-Drehung) - oder None, wenn erbgut.json oder der Aufbau des
    Laufs fehlt. Braucht numpy und das Werkzeug (fse_aero), aber kein Qt."""
    schl = str(v.ordner)
    if schl in _PROFILE:
        return _PROFILE[schl]
    ergebnis = None
    try:
        import dataclasses

        import numpy as np

        from .. import optimize, parametrization, schleife, wing
        datei = _erbgut_datei(v)
        aufbau = _aufbau_des_laufs(Path(v.ordner)) if datei else None
        if datei and aufbau:
            konfig, haupt, namen, dna_pfad = aufbau
            felder = {f.name for f in dataclasses.fields(schleife.Laufkonfiguration)}
            lk = schleife.Laufkonfiguration(**{k: w for k, w in konfig.items() if k in felder})
            dna_datei = Path(dna_pfad) if dna_pfad else None
            if dna_datei is None or not dna_datei.exists():
                # aufbau.json kann von einem anderen Rechner stammen: dann das Modell
                # aus diesem Werkzeug nehmen (dasselbe profil_dna.npz)
                dna_datei = Path(__file__).resolve().parents[2] / "data" / "processed" / "profil_dna.npz"
            dna = parametrization.ProfileDNA.load(dna_datei)
            genom = np.array(json.loads(datei.read_text(encoding="utf-8"))["erbgut"], dtype=float)
            if not namen or len(namen) != lk.elemente:
                namen = [f"Element {i + 1}" for i in range(lk.elemente)]
            erbgut = optimize.Erbgut(dna=dna, space=lk.bauraum(), anzahl=lk.elemente,
                                     main_index=haupt, grenzen=lk.grenzen(),
                                     inverted=lk.abtriebsrichtung, namen=tuple(namen))
            elemente = erbgut.zu_elementen(genom)
            platziert = wing.assemble(dna, elemente, lk.abtriebsrichtung, haupt)
            ergebnis = [np.asarray(p.contour, dtype=float) for p in platziert] or None
    except Exception:              # noqa: BLE001 - ohne Umriss geht die Ansicht trotzdem
        ergebnis = None
    _PROFILE[schl] = ergebnis
    return ergebnis
