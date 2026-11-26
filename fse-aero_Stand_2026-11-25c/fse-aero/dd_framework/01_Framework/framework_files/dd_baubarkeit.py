"""DD-Erweiterung (18.11.2026): nur baubare Entwuerfe rechnen.

Im Original zieht das Framework die Anfangspopulation per LHS/Sobol und
laesst den Optimierer Kinder ohne Pruefung erzeugen. Beim Frontfluegel ist
nur ein kleiner Teil aller Zahlenkombinationen ueberhaupt baubar (Bauraum,
Spalt, Schlitz) - im ersten Lauf am 17.11.2026 war von 8 Startentwuerfen
nur einer baubar, und die Optimierung kam nicht in Gang.

Diese Datei haengt eine externe Pruefung ein (Entscheidung Marco, 18.11.):

  - Anfangspopulation: nicht baubare Vorschlaege werden neu gezogen, bis
    alle Plaetze baubar sind.
  - Kinder: ein pymoo-Repair verschiebt sie, bis sie passen (Sehnen kuerzen,
    Overlap/Spalt verschieben); klappt das nicht, wird neu gezogen.

Eingeschaltet wird das in config.json unter optimizer.dd_baubarkeit:

    "dd_baubarkeit": {
        "enabled": true,
        "werkzeug": "<Ordner des Werkzeugs, z. B. fse-aero>",
        "modul": "fse_aero.dd_baubar",
        "aufbau": "<Pfad zu aufbau.json>"
    }

Das Modul muss eine Klasse Baubarkeit(aufbau, parameter_namen) mit
grenzen_setzen(), pruefen(x), reparieren(x, rng) und startpopulation(X, rng)
haben. Fehlt der Eintrag, laeuft alles wie im Original.
"""

from __future__ import annotations

import importlib
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from pymoo.core.repair import Repair

PROTOKOLL = "Baubarkeit.log"


class DDBaubarkeit:
    def __init__(self, pruefer, rng_seed: int, protokoll: Path | None):
        self.pruefer = pruefer
        self.rng = np.random.default_rng(rng_seed + 7919)
        self.protokoll = protokoll
        self.zaehler = {"baubar": 0, "repariert": 0, "neu_gezogen": 0, "aufgegeben": 0}

    def schreiben(self, text: str) -> None:
        print(text)
        if self.protokoll is not None:
            self.protokoll.parent.mkdir(parents=True, exist_ok=True)
            with open(self.protokoll, "a", encoding="utf-8") as datei:
                datei.write(f"{datetime.now():%H:%M:%S}  {text}\n")

    def startpopulation(self, vektoren, start_behalten: bool) -> list[list[float]]:
        neu, info = self.pruefer.startpopulation(np.asarray(vektoren, dtype=float),
                                                 self.rng, start_behalten=start_behalten)
        text = (f"Baubarkeit Anfangspopulation: {info['baubar_vorgeschlagen']} von "
                f"{len(neu)} Vorschlaegen baubar, {info['neu_gezogen']} neu gezogen "
                f"({info['versuche']} Versuche)")
        if info.get("startdesign_baubar") is False:
            text += "; Startdesign NICHT baubar - ersetzt"
        if info.get("vorgegeben"):
            text += (f"; {info['vorgegeben']} Entwuerfe aus startgeneration.json "
                     "(im AeroTool ausgewaehlt)")
        if info.get("literatur"):
            text += (f"; {info['literatur']} Literatur-Startentwurf/-entwuerfe (V13: Lage "
                     "der Flaps aus dem Motorsport mit Bodeneffekt)")
        if info["nicht_gefunden"]:
            text += f"; {info['nicht_gefunden']} Platz/Plaetze ohne baubaren Entwurf"
        self.schreiben(text)
        return [list(map(float, zeile)) for zeile in neu]

    def repair(self) -> Repair:
        return _KinderReparatur(self)


class _KinderReparatur(Repair):
    def __init__(self, haken: DDBaubarkeit):
        super().__init__()
        self.haken = haken

    def _do(self, problem, X, **kwargs):
        X = np.array(X, dtype=float, copy=True)
        for zeile in range(len(X)):
            x, bericht = self.haken.pruefer.reparieren(X[zeile], self.haken.rng)
            X[zeile] = x
            self.haken.zaehler[bericht.art] = self.haken.zaehler.get(bericht.art, 0) + 1
            if bericht.art != "baubar":
                self.haken.schreiben(f"Kind {bericht.art} (Verstoss vorher "
                                     f"{bericht.vorher:.3f}): " + " | ".join(bericht.schritte))
        return X


def laden(optimizer_config: dict, parameter_space, rng_seed: int,
          run_directory: Path | None = None) -> DDBaubarkeit | None:
    """Liest optimizer.dd_baubarkeit; None = ausgeschaltet (wie im Original)."""
    einstellung = optimizer_config.get("dd_baubarkeit")
    if not einstellung or not einstellung.get("enabled", True):
        return None
    werkzeug = str(Path(einstellung["werkzeug"]).resolve())
    if werkzeug not in sys.path:
        sys.path.insert(0, werkzeug)
    modul = importlib.import_module(einstellung.get("modul", "fse_aero.dd_baubar"))
    pruefer = modul.Baubarkeit(Path(einstellung["aufbau"]), list(parameter_space.names))
    pruefer.grenzen_setzen(parameter_space.lower_bounds, parameter_space.upper_bounds)
    protokoll = (Path(run_directory) / "03_Ergebnisse" / PROTOKOLL) if run_directory else None
    haken = DDBaubarkeit(pruefer, rng_seed, protokoll)
    haken.schreiben(f"Baubarkeit eingeschaltet ({einstellung.get('modul', 'fse_aero.dd_baubar')}, "
                    f"{Path(einstellung['aufbau']).name})")
    return haken
