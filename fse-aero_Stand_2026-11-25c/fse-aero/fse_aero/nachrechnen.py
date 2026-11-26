"""
Eine Variante noch einmal rechnen und die Simulation aufheben (seit 22.11.2026).

Wozu: Im Lauf wird keine .sim gespeichert (Platz, Phis Wunsch). Will man
sich eine Variante genauer in Star-CCM+ ansehen (Netz, Stromlinien, eigene
Szenen), rechnet man genau diese Variante noch einmal - mit derselben
Geometrie, demselben Makro, denselben Winkeln - und behaelt diesmal fall.sim.

Ablauf:
  1. Aus dem Variantenordner die Eingaben kopieren (geometrie.step, die
     Uebersicht gen_..._kandidat_...txt mit den Winkeln, profil_*.txt,
     erbgut.json) - nach FSE_Testlauf/Nachrechnen/<Lauf>_<Kennung>_<Zeit>.
  2. starccm.rechne_fall mit sim_speichern = an. Lokal oder auf dem HPC -
     wie starccm: ausfuehrung in der Konfiguration (auf dem HPC kommt dann
     auch die .sim zurueck).
  3. Danach liegt fall.sim im neuen Ordner (das Makro speichert sie dort).

Aufruf: python -m fse_aero.cli nachrechnen <Variantenordner>
Im AeroTool: Knopf "Nachrechnen (.sim) …" bzw. Rechtsklick aufs Bild.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

EINGABEN = ("geometrie.step", "gen_*_kandidat_*.txt", "profil_*.txt", "profil.txt",
            "erbgut.json", "abgleich.json", "abgleich.txt", "herkunft.txt")


def standard_ziel() -> Path:
    return Path.home() / "FSE_Testlauf" / "Nachrechnen"


def _sauber(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_")[:60] or "variante"


def eingaben_finden(variante: Path) -> list[Path]:
    """Die Eingabedateien der Variante - im Ordner selbst oder (nach dem
    Aufraeumen der Werkstatt) im Unterordner Daten."""
    variante = Path(variante)
    gefunden: dict[str, Path] = {}
    for ort in (variante / "Daten", variante):
        if not ort.is_dir():
            continue
        for muster in EINGABEN:
            for d in sorted(ort.glob(muster)):
                if d.is_file():
                    gefunden.setdefault(d.name, d)
    return list(gefunden.values())


def vorbereiten(variante: Path, ziel_wurzel: Path | None = None, name: str = "") -> Path:
    """Neuen Ordner mit den Eingaben der Variante anlegen. Rueckgabe: der Ordner."""
    variante = Path(variante)
    dateien = eingaben_finden(variante)
    if not any(d.name == "geometrie.step" for d in dateien):
        raise FileNotFoundError(f"In {variante} (und Daten/) liegt keine geometrie.step - "
                                "die Variante laesst sich nicht nachrechnen.")
    if not any(re.match(r"gen_.*_kandidat_.*\.txt$", d.name) for d in dateien):
        raise FileNotFoundError(f"In {variante} fehlt die Uebersicht gen_..._kandidat_...txt.")
    teile = variante.resolve().parents
    # DD: <Projekt>/<Datum>_Optimization/02_Prozessdateien/01_Varianten/OPT_...
    # eigener GA: <Lauf>/gen_NNN/kandidat_NN
    lauf = (teile[3].name if variante.parent.name == "01_Varianten" and len(teile) > 3
            else teile[1].name if len(teile) > 1 else "lauf")
    ziel = Path(ziel_wurzel or standard_ziel()) / (
        f"{_sauber(name or lauf)}_{_sauber(variante.name)}_{datetime.now():%Y%m%d_%H%M%S}")
    ziel.mkdir(parents=True)
    for d in dateien:
        shutil.copy2(d, ziel / d.name)
    (ziel / "NACHGERECHNET_VON.txt").write_text(
        f"Nachgerechnet am {datetime.now():%d.%m.%Y %H:%M} von:\n{variante}\n", encoding="utf-8")
    return ziel


def rechnen(ordner: Path, cfg, melden=print) -> tuple[bool, str]:
    """Den vorbereiteten Ordner mit gespeicherter .sim rechnen."""
    from dataclasses import replace

    from . import starccm
    einst = starccm.aus_config(cfg)
    einst = replace(einst, sim_speichern=True, gleichzeitig=1)
    return starccm.rechne_fall(Path(ordner), einst, melden=melden)
