r"""
Fertige Kandidaten in eine Ablage verschieben - z. B. den SharePoint-Ordner.

Warum
-----
Ein Kandidat mit Star-CCM+ hinterlaesst gut 20 MB (Bilder in 3840 px,
star.log, Verlaeufe, STEP, auf Wunsch fall.sim). Bei einigen hundert
Kandidaten reicht der Platz auf dem Rechner vor Ort nicht.

Gerechnet wird trotzdem LOKAL: Star-CCM+ schreibt waehrend der Rechnung
laufend, und ein Ordner, den OneDrive/SharePoint gleichzeitig hochlaedt,
sperrt Dateien und erzeugt Konfliktkopien. Erst wenn ein Kandidat fertig
ist (Flagge FERTIG), wird er in die Ablage kopiert. Danach werden lokal
die grossen Dateien geloescht - ERGEBNIS.txt, die Flaggen und die kleinen
Textdateien bleiben, denn daraus liest die Schleife ihre Zahlen. Lokal
bleiben so nur wenige KB je Kandidat.

    lokal:   laeufe/mini_studie/gen_001/kandidat_03/               ERGEBNIS.txt, FERTIG, ...
    Ablage:  <ablage>/2026-11-13_mini_studie/gen_001/kandidat_03/  alles, auch Bilder

Der Studienordner in der Ablage heisst JJJJ-MM-TT_Name (Regel in
Saison_2027\...\03_Simulation\03_Studien); das Datum ist der Start des
Laufs (lauf.json, "begonnen"). Beginnt der lokale Ordnername schon mit
einem Datum, bleibt er, wie er ist. .sim-Dateien (fall.sim zur
Fehlersuche) kommen nicht in die Ablage, sie bleiben lokal.

Die Dateien direkt im Laufordner und im Generationsordner (lauf.json,
Auswertungen) werden nach jeder Generation mitkopiert.

SharePoint auf dem Rechner
--------------------------
Ein mit OneDrive synchronisierter SharePoint-Ordner liegt zunaechst AUCH
auf der Festplatte. Damit er dort keinen Platz belegt, setzt die Ablage
unter Windows auf jede abgelegte Datei "Nur online verfuegbar" (attrib +U
-P): OneDrive laedt sie hoch und gibt den Platz danach frei. Ausserhalb von
OneDrive bewirkt das nichts und schadet nicht.

Scheitert das Kopieren (Ablage nicht erreichbar, voll), bleibt der
Kandidat einfach lokal liegen - verloren geht nichts, und der Lauf geht
weiter. Ein spaeterer Durchgang holt ihn nach.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Bleibt lokal: daraus liest die Schleife, und es ist klein.
LOKAL_BEHALTEN = {"ERGEBNIS.txt", "FERTIG", "BEREIT", "GEOMETRIE",
                  "erbgut.json", "parameter.txt", "sweep.csv"}
LOKAL_BEHALTEN_ENDUNGEN = {".txt", ".json"}
# ... ausser diesen, die gross werden koennen
GROSS_AUCH_WENN_TXT = {"star.log"}
MERKER = "ABGELEGT.txt"


def _ist_gross(datei: Path) -> bool:
    if datei.name in LOKAL_BEHALTEN or datei.name == MERKER:
        return False
    if datei.name in GROSS_AUCH_WENN_TXT:
        return True
    return datei.suffix.lower() not in LOKAL_BEHALTEN_ENDUNGEN


def _kopiere(quelle: Path, ziel: Path, versuche: int = 3) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    for versuch in range(versuche):
        try:
            shutil.copy2(quelle, ziel)
            if ziel.stat().st_size != quelle.stat().st_size:
                raise OSError(f"{ziel.name}: Groesse stimmt nach dem Kopieren nicht")
            return
        except OSError:
            if versuch == versuche - 1:
                raise
            time.sleep(2.0)


def nur_online(pfad: Path) -> None:
    """OneDrive: Dateien nach dem Hochladen von der Festplatte nehmen."""
    if sys.platform != "win32":
        return
    try:
        if pfad.is_dir():
            subprocess.run(["attrib", "+U", "-P", str(pfad / "*"), "/S", "/D"],
                           capture_output=True, timeout=120)
        subprocess.run(["attrib", "+U", "-P", str(pfad)], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


NICHT_ABLEGEN = {".sim", ".sim~"}


def studienname(laufordner: Path) -> str:
    """JJJJ-MM-TT_Name - das Datum aus lauf.json (Start des Laufs)."""
    laufordner = Path(laufordner).resolve()
    name = laufordner.name
    if re.match(r"^\d{4}-\d{2}-\d{2}_", name):
        return name
    datum = ""
    try:
        zustand = json.loads((laufordner / "lauf.json").read_text(encoding="utf-8"))
        datum = str(zustand.get("begonnen", ""))[:10]
    except (OSError, ValueError):
        pass
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", datum):
        try:
            datum = time.strftime("%Y-%m-%d", time.localtime(laufordner.stat().st_ctime))
        except OSError:
            datum = time.strftime("%Y-%m-%d")
    return f"{datum}_{name}"


def zielordner(ordner: Path, laufordner: Path, ablage: Path) -> Path:
    """Wo ein Ordner des Laufs in der Ablage hingehoert."""
    ordner, laufordner = Path(ordner).resolve(), Path(laufordner).resolve()
    return Path(ablage) / studienname(laufordner) / ordner.relative_to(laufordner)


def kandidat_ablegen(ordner: Path, laufordner: Path, ablage: str | Path,
                     online: bool = True, melden=lambda _t: None) -> bool:
    """Einen fertigen Kandidaten in die Ablage kopieren, lokal verschlanken.

    Rueckgabe True, wenn er jetzt in der Ablage liegt.
    """
    if not ablage:
        return False
    ordner = Path(ordner)
    try:
        ziel = zielordner(ordner, laufordner, Path(ablage))
        dateien = [d for d in sorted(ordner.rglob("*"))
                   if d.is_file() and d.suffix.lower() not in NICHT_ABLEGEN]
        for datei in dateien:
            _kopiere(datei, ziel / datei.relative_to(ordner))
        (ziel / MERKER).unlink(missing_ok=True)
    except (OSError, ValueError) as fehler:
        melden(f"  {ordner.name}: Ablage nicht moeglich ({fehler}) - bleibt lokal")
        return False
    # Erst jetzt, wo alles drueben ist, lokal aufraeumen.
    for datei in dateien:
        if _ist_gross(datei):
            try:
                datei.unlink()
            except OSError:
                pass                       # Windows gibt manches spaet frei - egal
    (ordner / MERKER).write_text(f"{ziel}\n", encoding="utf-8")
    if online:
        nur_online(ziel)
    return True


def lauf_spiegeln(laufordner: Path, ablage: str | Path, online: bool = True,
                  melden=lambda _t: None) -> None:
    """Die Dateien des Laufs und der Generationen (ohne Kandidaten) kopieren."""
    if not ablage:
        return
    laufordner = Path(laufordner)
    ziel = Path(ablage) / studienname(laufordner)
    try:
        for datei in sorted(laufordner.rglob("*")):
            if not datei.is_file() or datei.suffix.lower() in NICHT_ABLEGEN:
                continue
            teile = datei.relative_to(laufordner).parts
            if any(t.startswith("kandidat_") for t in teile[:-1]):
                continue                    # Kandidaten macht kandidat_ablegen
            _kopiere(datei, ziel / datei.relative_to(laufordner))
    except OSError as fehler:
        melden(f"  Ablage: Laufdateien nicht kopiert ({fehler})")
        return
    if online:
        nur_online(ziel)


def nachholen(laufordner: Path, ablage: str | Path, online: bool = True,
              melden=lambda _t: None) -> int:
    """Fertige Kandidaten, die noch nicht abgelegt sind (z. B. Ablage war
    weg), jetzt ablegen. Rueckgabe: wie viele."""
    if not ablage:
        return 0
    anzahl = 0
    for fertig in sorted(Path(laufordner).glob("gen_*/kandidat_*/FERTIG")):
        ordner = fertig.parent
        if not (ordner / MERKER).exists():
            anzahl += kandidat_ablegen(ordner, laufordner, ablage, online, melden)
    return anzahl
