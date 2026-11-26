"""
Der Treiber: haelt die Kette am Laufen, egal wer ihn aufruft.

Was hier passiert
-----------------
Ein Schleifenlauf besteht immer aus denselben vier Handgriffen je Kandidat:

    Punktdateien  ->  CAD  ->  Abgleich  ->  Bewertung  ->  Flagge FERTIG

Dieses Modul kann genau das - einmal, sauber, mit Fehlerbehandlung. Wer es
aufruft, ist ihm gleich: das Kommandozeilenwerkzeug (tools/schleife.py),
das Studienfenster (studie.py) oder spaeter irgendein Skript auf dem
Rechenknoten. Vorher stand diese Logik im Kommandozeilenwerkzeug, und das
Fenster haette sie abschreiben muessen. Zwei Kopien derselben Kette waeren
genau der Fehler, den man ein halbes Jahr spaeter nicht mehr findet: Man
repariert etwas in der einen und wundert sich, warum es in der anderen
weiter schiefgeht.

Die Reihenfolge ist kein Zufall
-------------------------------
Der Abgleich sitzt VOR der Bewertung. Eine falsch aufgebaute Geometrie
faellt hier in Sekunden auf; in der Simulation kostet sie Stunden und
liefert am Ende eine Zahl, die zu keinem Entwurf gehoert.

Die Flagge FERTIG wird immer ganz zuletzt geschrieben, nach den Nutzdaten.
Das ist die gesamte Absicherung dagegen, dass jemand eine halb
geschriebene Datei liest.

Anhalten
--------
Jede laengere Schleife fragt `abbrechen()`. Gibt die Funktion True zurueck,
kommt der Treiber beim naechsten Zwischenschritt heraus - nicht mitten im
Schreiben einer Datei. Ein angehaltener Lauf ist damit kein kaputter Lauf:
Der Zustand steht auf der Platte, und derselbe Aufruf setzt ihn fort.
"""

from __future__ import annotations

import shlex
import threading
from concurrent.futures import ThreadPoolExecutor
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import abgleich as abgleich_modul
from . import ablage, kern, schleife, starccm

# Die eingebauten Betriebsarten. Alles andere gilt als Programmaufruf.
CAD_PYTHON = "python"
# Flagge im Kandidatenordner: Geometrie steht und ist nachgemessen. Noetig,
# damit ein Lauf, der auf die Simulation wartet, nicht bei jedem Blick auf
# die Ordner die STEP neu baut.
FLAGGE_GEOMETRIE = "GEOMETRIE"
# Gar keine Geometrie bauen. Sinnvoll, solange mit dem Panelverfahren
# bewertet wird: Das rechnet aus der Kontur, die das Programm ohnehin hat,
# und nicht aus der STEP. Der Umweg ueber CAD und Abgleich beweist dann nur
# die Kette - und kostet bei einem schnellen Probelauf nur Zeit.
CAD_AUS = "aus"
BEWERTUNG_PANEL = "panel"
BEWERTUNG_WARTEN = "warten"
# Star-CCM+ mit dem Makro FseFall.java, Einstellungen aus config/default.yaml
# (Abschnitt starccm:). Eine Rechnung nach der anderen - oder bis zu
# `gleichzeitig` parallel (starccm.StarEinstellungen).
BEWERTUNG_STARCCM = "starccm"
# Zwischen zwei parallelen Starts kurz warten: Star-CCM+ holt beim Start die
# Lizenz und kopiert seinen Server hoch - zwoelf Starts in derselben Sekunde
# muss man niemandem zumuten.
STARTABSTAND_S = 5.0


@dataclass
class Einstellungen:
    """Wie die Kette gefahren wird - nicht, was gerechnet wird."""

    # "python" baut die STEP mit dem eingebauten CAD-Kern, "aus" baut gar
    # keine, alles andere gilt als Programmaufruf und bekommt den
    # Kandidatenordner als letztes Argument.
    cad: str = CAD_PYTHON
    # "panel" bewertet mit dem eingebauten Panelverfahren (nur zum
    # Ausprobieren), "warten" rechnet gar nichts selbst und wartet auf
    # Ergebnisse von anderswo, alles andere ist ein Programmaufruf.
    bewertung: str = BEWERTUNG_PANEL
    abgleich: bool = True
    toleranz_mm: float = 0.20
    warte_s: float = 10.0
    # Nur fuer bewertung = "starccm": wie Star-CCM+ aufgerufen wird.
    star: starccm.StarEinstellungen | None = None


def pruefe_einstellungen(einst: Einstellungen) -> list[str]:
    """Was vor dem Start fehlt. Leer = es kann losgehen.

    Lieber einmal vorher als 24-mal hintereinander: Ohne diese Pruefung
    scheitert bei einem falschen Pfad jeder Kandidat einer Generation
    einzeln, und am Ende steht eine Generation voller Fehlschlaege da.
    """
    if einst.bewertung == BEWERTUNG_STARCCM:
        if einst.star is None:
            return ["Star-CCM+ ist gewaehlt, aber es fehlen die Einstellungen "
                    "(Abschnitt starccm: in config/default.yaml)."]
        return starccm.pruefe_einrichtung(einst.star)
    return []


def _still(_text: str) -> None:
    """Standardmeldung: keine."""


def _weiter() -> bool:
    """Standardabbruch: keiner."""
    return False


# ----------------------------------------------------------------------
# Die einzelnen Handgriffe
# ----------------------------------------------------------------------


def fremdes_programm(befehl: str, ordner: Path) -> tuple[bool, str]:
    """Ruft ein fremdes Programm mit dem Kandidatenordner als Argument auf.

    Ein Shell-Skript wird ueber bash gestartet, falls vorhanden - unter
    Windows gibt es das oft nur in der Git-Bash.
    """
    teile = shlex.split(befehl, posix=(sys.platform != "win32"))
    # Unter Windows laesst shlex die Anfuehrungszeichen stehen
    # ("C:\Program Files\...\prog.exe"). Die muessen weg, sonst setzt
    # subprocess sie ein zweites Mal und der Pfad stimmt nicht mehr.
    teile = [t[1:-1] if len(t) >= 2 and t[0] == t[-1] == '"' else t
             for t in teile]
    if teile and teile[0].endswith(".sh"):
        bash = shutil.which("bash")
        if bash is None:
            return False, (f"'{teile[0]}' ist ein Shell-Skript, aber auf diesem "
                           "Rechner gibt es kein bash. Entweder Git-Bash "
                           "installieren oder einen Haken nehmen, der ohne "
                           "auskommt.")
        teile = [bash] + teile
    try:
        lauf = subprocess.run(teile + [str(ordner)], capture_output=True,
                              text=True, errors="replace")
    except OSError as fehler:
        return False, str(fehler)
    if lauf.returncode != 0:
        letzte = (lauf.stderr or lauf.stdout or "").strip().splitlines()
        return False, (letzte[-1][:200] if letzte else f"Rueckgabewert {lauf.returncode}")
    return True, (lauf.stdout or "").strip()


def cad_schritt(art: str, ordner: Path) -> tuple[bool, str]:
    """Aus den Uebergabedateien eine geometrie.step machen."""
    if art == CAD_AUS:
        return True, ""
    ziel = ordner / "geometrie.step"
    ziel.unlink(missing_ok=True)

    if art == CAD_PYTHON:
        try:
            kern.geometrie_aus_ordner(ordner)
        except kern.KernFehler as fehler:
            return False, str(fehler).splitlines()[0]
        except Exception as fehler:          # kaputte Geometrie, nicht der Kern
            return False, f"{type(fehler).__name__}: {fehler}"
    else:
        ok, meldung = fremdes_programm(art, ordner)
        if not ok:
            return False, meldung or "CAD fehlgeschlagen"

    if not ziel.exists():
        return False, "geometrie.step wurde nicht hinterlassen"
    return True, ""


def abgleich_schritt(ordner: Path, toleranz_mm: float) -> tuple[bool, str]:
    """Die zurueckgekommene STEP gegen die Vorgabe nachmessen."""
    try:
        bericht = abgleich_modul.vergleiche(ordner, ordner / "geometrie.step",
                                            toleranz_kontur_mm=float(toleranz_mm))
    except abgleich_modul.AbgleichFehler as fehler:
        return False, str(fehler)
    abgleich_modul.schreibe_bericht(bericht, ordner)
    if bericht.bestanden:
        return True, f"groesste Abweichung {bericht.abweichung_max_mm:.3f} mm"
    return False, (bericht.meldungen[0] if bericht.meldungen
                   else "weicht von der Vorgabe ab")


def bewertungs_schritt(art: str, lauf: schleife.Lauf, nummer: int,
                       ordner: Path, star: starccm.StarEinstellungen | None = None,
                       melden=_still, abbrechen=_weiter) -> tuple[bool, str]:
    """Den Kandidaten bewerten und ERGEBNIS.txt hinterlassen.

    Mit Anstellwinkel-Sweep steht danach je Konfiguration ein Satz
    konfig_<i>_... darin; die repraesentative (hoechster Abtrieb oder Phis Regel) wird
    gleich ausgewertet und steht in sweep.csv.
    """
    ok, meldung = _bewerten(art, lauf, nummer, ordner, star, melden, abbrechen)
    if (ordner / schleife.ERGEBNISDATEI).exists() and schleife.sweep_datei_auswerten(ordner):
        werte = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
        if "repraesentant_winkel_grad" in werte:
            melden(f"  {ordner.name}: Sweep {int(werte.get('sweep_gelungen', 0))}/"
                   f"{int(werte.get('sweep_konfigurationen', 0))} Winkel - repraesentativ "
                   f"{werte['repraesentant_winkel_grad']:+g} Grad")
        elif ok:
            return False, str(werte.get("grund", "keine Konfiguration gelungen"))
    return ok, meldung


def _bewerten(art: str, lauf: schleife.Lauf, nummer: int, ordner: Path,
              star: starccm.StarEinstellungen | None, melden, abbrechen) -> tuple[bool, str]:
    if art == BEWERTUNG_STARCCM:
        if star is None:
            return False, "Einstellungen fuer Star-CCM+ fehlen"
        return starccm.rechne_fall(ordner, star, melden, abbrechen)

    if art == BEWERTUNG_PANEL:
        werte = lauf.bewerte_mit_panelverfahren(nummer)
        schleife.schreibe_ergebnis(ordner / schleife.ERGEBNISDATEI, werte)
        if werte.get("status") != "ok":
            return False, str(werte.get("grund", "unbekannt"))
        return True, ""

    ok, meldung = fremdes_programm(art, ordner)
    if not ok:
        return False, meldung or "Bewertung fehlgeschlagen"
    if not (ordner / schleife.ERGEBNISDATEI).exists():
        return False, f"{schleife.ERGEBNISDATEI} fehlt"
    return True, ""


def abschliessen(ordner: Path) -> None:
    """Die Flagge FERTIG setzen - immer als Letztes."""
    (ordner / schleife.FLAGGE_FERTIG).write_text(
        datetime.now().isoformat(timespec="seconds") + "\n", encoding="ascii")


def gescheitert(ordner: Path, grund: str) -> None:
    """Kandidat als gescheitert abschliessen, mit Grund zum Nachlesen.

    Was schon in ERGEBNIS.txt steht (z. B. Cl, Cd und Rueckstroemung einer
    Rechnung, die nicht zur Ruhe kam), bleibt stehen - nur status und
    grund werden gesetzt.
    """
    datei = ordner / schleife.ERGEBNISDATEI
    werte = {}
    if datei.exists():
        try:
            werte = dict(schleife.lies_ergebnis(datei))
        except (OSError, ValueError):
            werte = {}
    werte.update({"status": "fehler", "grund": grund})
    schleife.schreibe_ergebnis(datei, werte)
    abschliessen(ordner)


def _ablegen(lauf: schleife.Lauf, ordner: Path, einst: Einstellungen, melden) -> None:
    """Fertigen Kandidaten in die Ablage (SharePoint) - nur bei Star-CCM+."""
    star = einst.star
    if einst.bewertung != BEWERTUNG_STARCCM or star is None or not star.ablage:
        return
    if ablage.kandidat_ablegen(ordner, lauf.ordner, star.ablage,
                               star.ablage_nur_online, melden):
        melden(f"  {ordner.name}: in der Ablage")


# ----------------------------------------------------------------------
# Eine Generation
# ----------------------------------------------------------------------


def offene_kandidaten(lauf: schleife.Lauf, generation: int | None = None) -> list[Path]:
    """Alle Ordner, die exportiert, aber noch nicht bewertet sind."""
    gen = lauf.generationsordner(generation)
    return [o for o in sorted(gen.glob("kandidat_*"))
            if o.is_dir()
            and (o / schleife.FLAGGE_BEREIT).exists()
            and not (o / schleife.FLAGGE_FERTIG).exists()]


def geometrie_abarbeiten(ordner: Path, einst: Einstellungen,
                         melden=_still) -> bool:
    """CAD und Abgleich fuer einen Kandidaten - ohne die Bewertung.

    Bewusst getrennt von der Bewertung. Der uebliche Fall ist naemlich,
    dass beides an verschiedenen Orten passiert: Die Geometrie entsteht
    hier in Sekunden, die Simulation laeuft Stunden spaeter auf dem
    Rechenknoten. Frueher sprang dieses Programm komplett ab, sobald es
    auf die Simulation warten sollte - und baute dann auch die STEP
    nicht mehr, auf die die Simulation wartete. Beide haetten
    aufeinander gewartet.
    """
    kurz = ordner.name
    if einst.cad == CAD_AUS:
        return True
    if (ordner / FLAGGE_GEOMETRIE).exists():
        return True                      # schon gebaut und nachgemessen

    melden(f"  {kurz}: CAD")
    ok, grund = cad_schritt(einst.cad, ordner)
    if not ok:
        melden(f"  {kurz}: CAD fehlgeschlagen - {grund}")
        gescheitert(ordner, f"CAD fehlgeschlagen: {grund}")
        return False

    if einst.abgleich:
        melden(f"  {kurz}: Abgleich")
        ok, meldung = abgleich_schritt(ordner, einst.toleranz_mm)
        if not ok:
            melden(f"  {kurz}: CAD weicht ab - {meldung}")
            gescheitert(ordner, f"CAD weicht von der Vorgabe ab: {meldung}")
            return False

    (ordner / FLAGGE_GEOMETRIE).write_text(
        datetime.now().isoformat(timespec="seconds") + "\n", encoding="ascii")
    return True


def kandidat_abarbeiten(lauf: schleife.Lauf, ordner: Path,
                        einst: Einstellungen, melden=_still,
                        abbrechen=_weiter) -> bool:
    """CAD, Abgleich, Bewertung fuer genau einen Kandidaten."""
    if not geometrie_abarbeiten(ordner, einst, melden):
        return False
    return bewertung_abarbeiten(lauf, ordner, einst, melden, abbrechen)


def bewertung_abarbeiten(lauf: schleife.Lauf, ordner: Path,
                         einst: Einstellungen, melden=_still,
                         abbrechen=_weiter) -> bool:
    """Nur die Bewertung eines Kandidaten, dessen Geometrie schon steht."""
    nummer = int(ordner.name.split("_")[1])
    kurz = ordner.name
    melden(f"  {kurz}: Bewertung")
    ok, grund = bewertungs_schritt(einst.bewertung, lauf, nummer, ordner,
                                   einst.star, melden, abbrechen)
    if not ok and grund == starccm.ANGEHALTEN:
        # Nicht als gescheitert abhaken: Der Kandidat bleibt offen und
        # wird beim Fortsetzen von vorn gerechnet.
        melden(f"  {kurz}: angehalten - wird beim Fortsetzen neu gerechnet")
        return False
    if not ok:
        melden(f"  {kurz}: Bewertung fehlgeschlagen - {grund}")
        gescheitert(ordner, f"Bewertung fehlgeschlagen: {grund}")
        _ablegen(lauf, ordner, einst, melden)
        return False

    abschliessen(ordner)
    _ablegen(lauf, ordner, einst, melden)
    if einst.bewertung == BEWERTUNG_STARCCM and grund:
        melden(f"  {kurz}: fertig ({grund})")      # Rechendauer
    else:
        melden(f"  {kurz}: fertig")
    return True


def generation_abarbeiten(lauf: schleife.Lauf, einst: Einstellungen,
                          melden=_still, abbrechen=_weiter) -> bool:
    """Alle offenen Kandidaten der laufenden Generation.

    Rueckgabe: False, wenn zwischendurch abgebrochen wurde.
    """
    parallel = (einst.star.gleichzeitig if einst.bewertung == BEWERTUNG_STARCCM
                and einst.star is not None else 1)
    if parallel > 1:
        return _generation_parallel(lauf, einst, parallel, melden, abbrechen)
    for ordner in offene_kandidaten(lauf):
        if abbrechen():
            return False
        if einst.bewertung == BEWERTUNG_WARTEN:
            # Die Geometrie entsteht trotzdem hier - nur bewertet wird
            # anderswo. Danach bleibt der Kandidat offen, bis von dort
            # ERGEBNIS.txt und die Flagge FERTIG kommen.
            geometrie_abarbeiten(ordner, einst, melden)
        else:
            kandidat_abarbeiten(lauf, ordner, einst, melden, abbrechen)
    return True


def _generation_parallel(lauf: schleife.Lauf, einst: Einstellungen,
                         parallel: int, melden=_still, abbrechen=_weiter) -> bool:
    """Erst alle Geometrien (Sekunden, nacheinander), dann bis zu
    `parallel` Star-CCM+-Rechnungen gleichzeitig.

    Der CAD-Kern laeuft bewusst nicht in mehreren Faeden: Er ist schnell
    genug, und ob OpenCascade das vertraegt, will hier niemand
    herausfinden muessen.
    """
    bereit = []
    for ordner in offene_kandidaten(lauf):
        if abbrechen():
            return False
        if geometrie_abarbeiten(ordner, einst, melden):
            bereit.append(ordner)
    if not bereit:
        return True
    anzahl = min(parallel, len(bereit))
    melden(f"  {len(bereit)} Kandidaten, bis zu {anzahl} gleichzeitig "
           f"mit je {einst.star.kerne} Kernen")
    startsperre = threading.Lock()
    letzter_start = [0.0]

    def eine(ordner: Path) -> bool:
        with startsperre:                # Starts etwas auseinanderziehen
            warten = letzter_start[0] + STARTABSTAND_S - time.monotonic()
            while warten > 0 and not abbrechen():
                time.sleep(min(0.5, warten))
                warten -= 0.5
            letzter_start[0] = time.monotonic()
        if abbrechen():
            return False
        return bewertung_abarbeiten(lauf, ordner, einst, melden, abbrechen)

    with ThreadPoolExecutor(max_workers=anzahl) as pool:
        list(pool.map(eine, bereit))
    return not abbrechen()


def auf_ergebnisse_warten(lauf: schleife.Lauf, einst: Einstellungen,
                          melden=_still, abbrechen=_weiter) -> bool:
    """Wartet, bis jeder Kandidat der Generation die Flagge FERTIG traegt."""
    gen = lauf.generationsordner()
    while True:
        offen = [o for o in sorted(gen.glob("kandidat_*"))
                 if o.is_dir() and not (o / schleife.FLAGGE_FERTIG).exists()]
        if not offen:
            return True
        if abbrechen():
            return False
        melden(f"  warte auf {len(offen)} Kandidaten ...")
        # In kleinen Schritten schlafen, damit ein Abbruch nicht erst nach
        # der vollen Wartezeit ankommt.
        schlaf = max(float(einst.warte_s), 0.5)
        while schlaf > 0.0 and not abbrechen():
            time.sleep(min(0.5, schlaf))
            schlaf -= 0.5


def eine_generation(lauf: schleife.Lauf, einst: Einstellungen,
                    melden=_still, abbrechen=_weiter) -> dict:
    """Eine ganze Generation: abarbeiten, warten, naechste zeugen.

    Rueckgabe wie Lauf.naechste_generation(), zusaetzlich:
        {"abgebrochen": True}   wenn der Aufrufer angehalten hat
        {"fehler": "..."}       wenn die Generation nicht auswertbar war
    """
    generation = lauf.generation
    melden(f"Generation {generation} - arbeite "
           f"{lauf.generationsordner()} ab.")

    if not generation_abarbeiten(lauf, einst, melden, abbrechen):
        return {"abgebrochen": True, "generation": generation}
    if not auf_ergebnisse_warten(lauf, einst, melden, abbrechen):
        return {"abgebrochen": True, "generation": generation}

    (lauf.generationsordner() / schleife.FLAGGE_ALLE_FERTIG).write_text(
        datetime.now().isoformat(timespec="seconds") + "\n", encoding="ascii")
    melden(f"Generation {generation} vollstaendig bewertet.")

    try:
        ergebnis = lauf.naechste_generation()
    except RuntimeError as fehler:
        melden(f"ABBRUCH: {fehler}")
        return {"fehler": str(fehler), "generation": generation}

    star = einst.star
    if einst.bewertung == BEWERTUNG_STARCCM and star is not None and star.ablage:
        # Was beim ersten Versuch nicht ging (Ablage kurz weg), jetzt nachholen,
        # dazu lauf.json, Auswertungen und Bilder des Laufs.
        nachgeholt = ablage.nachholen(lauf.ordner, star.ablage, star.ablage_nur_online, melden)
        if nachgeholt:
            melden(f"  Ablage: {nachgeholt} Kandidat(en) nachgeholt")
        ablage.lauf_spiegeln(lauf.ordner, star.ablage, star.ablage_nur_online, melden)

    if ergebnis["fertig"]:
        melden(f"Lauf abgeschlossen nach {ergebnis['generation']} Generationen.")
        melden(f"Grund: {ergebnis.get('grund', 'unbekannt')}")
        for pfad in ergebnis.get("bericht") or []:
            melden(f"  {pfad}")
    else:
        melden(f"Generation {ergebnis['generation']}: "
               f"{ergebnis['exportiert']} Kandidaten exportiert, "
               f"{ergebnis['aussortiert']} vom Vorfilter aussortiert"
               + (f", {ergebnis['uebernommen']} unveraendert - Ergebnis uebernommen"
                  if ergebnis.get('uebernommen') else "") + ".")
    return ergebnis


def fahre(lauf: schleife.Lauf, einst: Einstellungen,
          melden=_still, abbrechen=_weiter) -> dict:
    """Generation um Generation, bis der Lauf endet oder jemand anhaelt."""
    while True:
        ergebnis = eine_generation(lauf, einst, melden, abbrechen)
        if ergebnis.get("abgebrochen") or ergebnis.get("fehler"):
            return ergebnis
        if ergebnis.get("fertig"):
            return ergebnis
        if abbrechen():
            return {"abgebrochen": True, "generation": lauf.generation}
