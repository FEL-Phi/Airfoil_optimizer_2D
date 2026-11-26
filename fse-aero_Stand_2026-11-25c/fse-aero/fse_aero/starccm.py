"""
Star-CCM+ fuer einen Kandidaten starten - und sauber wieder beenden.

Was hier passiert
-----------------
Fuer jeden Kandidaten wird Star-CCM+ einmal ohne Oberflaeche gestartet:

    starccm+ -batch FseFall.java -np 4 basis.sim

Star-CCM+ oeffnet dabei die Basis-Simulation und arbeitet das Makro
FseFall.java ab. Das Makro holt sich den Kandidatenordner aus der
Umgebungsvariablen FSE_FALL, tauscht das Profil, vernetzt, rechnet und
schreibt ERGEBNIS.txt in den Ordner. Die Basis-Simulation selbst wird
dabei nie gespeichert - jeder Kandidat beginnt mit genau derselben Datei.

Dieses Modul kuemmert sich um alles drumherum:

    - vor dem Start pruefen, ob Programm, Basis-Simulation und Makro da
      sind (pruefe_einrichtung) - damit nicht 24 Kandidaten nacheinander
      an derselben falschen Pfadangabe scheitern
    - die Ausgabe von Star-CCM+ als star.log in den Kandidatenordner legen
    - eine Rechnung, die haengt, nach dem Zeitlimit beenden - und zwar mit
      allen Unterprozessen. Star-CCM+ startet hinter dem Aufruf einen
      eigenen Server; bliebe der haengen, hielte er die einzige Lizenz fest
    - wenn das Makro keine ERGEBNIS.txt hinterlassen hat, eine schreiben,
      die sagt, warum

Die Einstellungen stehen in config/default.yaml unter `starccm:`.

Mehrere Rechnungen gleichzeitig
-------------------------------
Voreingestellt laeuft ein Star-CCM+ nach dem anderen (`gleichzeitig: 1`).
Mit mehr Lizenzen und Kernen, etwa auf dem HPC, rechnet der Treiber bis zu
`gleichzeitig` Kandidaten einer Generation parallel, jeden mit `kerne`
Kernen. Dann bekommt jede Rechnung ihre eigene Kopie der Basis-Simulation
im Kandidatenordner (basis_kopie.sim, wird danach geloescht) - zwei
Star-CCM+, die dieselbe Datei oeffnen, sind ein Risiko, das man fuer 2 MB
Kopie nicht eingehen muss. Faustregel fuer 2D: mehr als etwa 16 bis 20
Kerne je Rechnung bringen kaum noch etwas; lieber mehr Rechnungen
gleichzeitig.

Mehrere Lizenz-Schluessel (seit 13.11.2026)
-------------------------------------------
Statt den Power-on-Demand-Schluessel in `zusatz` zu schreiben, kann unter
`starccm: lizenz_datei` eine Textdatei auf diesem Rechner stehen - NICHT in
SharePoint, der Schluessel ist geheim. Je Zeile ein Schluessel, dahinter
optional, wie viele Rechnungen er gleichzeitig tragen darf:

    # FSE Lizenzen
    AAAA-BBBB-CCCC-DDDD        <- 1 Rechnung
    EEEE-FFFF-GGGG-HHHH  4     <- bis zu 4 Rechnungen gleichzeitig

Jede Rechnung bekommt einen freien Platz aus dieser Liste und gibt ihn
danach zurueck. Mit `gleichzeitig: auto` rechnen so viele Kandidaten
parallel, wie die Datei Plaetze hat - hoechstens so viele, wie Kerne fuer
`kerne` je Rechnung da sind. Im star.log steht nur, welcher
Schluessel (Nummer) benutzt wurde, nie der Schluessel selbst.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import hpc as hpc_modul
from .dateien import ersetze as ersetze_sicher

ERGEBNISDATEI = "ERGEBNIS.txt"       # wie in schleife.py
PROTOKOLLDATEI = "star.log"
UMGEBUNG_FALL = "FSE_FALL"           # liest das Makro
UMGEBUNG_SPEICHERN = "FSE_SIM_SPEICHERN"
# Rueckmeldung, wenn jemand die Studie waehrend einer Rechnung anhaelt. Dann
# gibt es KEINE ERGEBNIS.txt: Der Kandidat bleibt offen und wird beim
# Fortsetzen neu gerechnet, statt als gescheitert zu zaehlen.
ANGEHALTEN = "angehalten"


@dataclass
class StarEinstellungen:
    """Wie Star-CCM+ aufgerufen wird. Alles aus config/default.yaml."""

    # Das Programm. Unter Windows meist der volle Pfad zu starccm+.bat
    # oder starccm+.exe im Ordner star\bin der Installation.
    programm: str = "starccm+"
    # Die Basis-Simulation, nach der Anleitung gebaut.
    simdatei: str = "basis.sim"
    # Das Makro. Relativ zum Projektordner oder als voller Pfad.
    makro: str = "tools/makros/FseFall.java"
    # Prozessorkerne je Rechnung.
    kerne: int = 4
    # So viele Kandidaten rechnen gleichzeitig (je eine Lizenz, je `kerne`
    # Kerne). 1 = einer nach dem anderen. In der Konfiguration auch "auto":
    # so viele, wie die Lizenzdatei Plaetze hat.
    gleichzeitig: int = 1
    # Textdatei mit Power-on-Demand-Schluesseln (siehe oben), leer = keine.
    lizenz_datei: str = ""
    # Lizenzserver fuer die Schluessel aus lizenz_datei.
    lizenzserver: str = "1999@flex.cd-adapco.com"
    # Fertige Kandidaten hierhin kopieren (z. B. SharePoint) und lokal nur
    # die kleinen Dateien behalten - siehe ablage.py. Leer = alles lokal.
    ablage: str = ""
    # In der Ablage "Nur online verfuegbar" setzen (OneDrive gibt den Platz frei).
    ablage_nur_online: bool = True
    # Weitere Argumente fuer Star-CCM+, z. B. ["-mesa"] fuer Bilder ohne
    # Grafikkarte oder Lizenzangaben wie ["-power", "-podkey", "..."].
    zusatz: list[str] = field(default_factory=list)
    # Nach so vielen Minuten wird eine Rechnung abgebrochen.
    zeitlimit_min: float = 120.0
    # Die fertig gerechnete Simulation je Kandidat aufheben (fall.sim im
    # Kandidatenordner). Nur zur Fehlersuche - die Dateien sind gross.
    sim_speichern: bool = False
    # Wo gerechnet wird: "lokal" (dieser Rechner) oder "hpc" (seit 20.11.2026,
    # siehe fse_aero/hpc.py und den Abschnitt hpc: in der Konfiguration).
    ausfuehrung: str = "lokal"
    hpc: object = None                   # hpc.HpcEinstellungen bei ausfuehrung = hpc


def aus_config(cfg) -> StarEinstellungen:
    """Die Einstellungen aus der Konfigurationsdatei lesen."""
    vorgabe = StarEinstellungen()

    def hole(name, ersatz):
        return cfg.get(f"starccm.{name}", ersatz)

    zusatz = hole("zusatz", []) or []
    if isinstance(zusatz, str):
        zusatz = zusatz.split()
    lizenz_datei = str(hole("lizenz_datei", "") or "").strip()
    ausfuehrung = str(hole("ausfuehrung", vorgabe.ausfuehrung) or "lokal").strip().lower()
    if ausfuehrung not in ("lokal", "hpc"):
        raise ValueError(f"starccm: ausfuehrung = '{ausfuehrung}' - erlaubt sind lokal und hpc")
    hpc_einst = hpc_modul.aus_config(cfg) if ausfuehrung == "hpc" else None
    gleichzeitig = hole("gleichzeitig", vorgabe.gleichzeitig)
    if str(gleichzeitig).strip().lower() in ("auto", "0", "none", ""):
        # So viele, wie Lizenzplaetze da sind - aber nie mehr, als Kerne
        # fuer `kerne` je Rechnung reichen (ueberbuchte Kerne bremsen alle).
        plaetze = len(_lies_plaetze_still(lizenz_datei))
        if hpc_einst is not None:
            reicht_fuer = max(1, hpc_einst.kerne_gesamt // hpc_einst.kerne)
        else:
            kerne_je = max(1, int(hole("kerne", vorgabe.kerne) or 1))
            reicht_fuer = max(1, (os.cpu_count() or kerne_je) // kerne_je)
        gleichzeitig = max(1, min(plaetze, reicht_fuer))
    return StarEinstellungen(
        programm=str(hole("programm", vorgabe.programm)),
        simdatei=str(cfg.path("starccm.simdatei")
                     if cfg.get("starccm.simdatei", None) else vorgabe.simdatei),
        makro=str(cfg.path("starccm.makro")
                  if cfg.get("starccm.makro", None) else vorgabe.makro),
        kerne=int(hole("kerne", vorgabe.kerne)),
        gleichzeitig=max(1, int(gleichzeitig or 1)),
        lizenz_datei=lizenz_datei,
        lizenzserver=str(hole("lizenzserver", vorgabe.lizenzserver) or vorgabe.lizenzserver),
        ablage=str(hole("ablage", "") or "").strip(),
        ablage_nur_online=bool(hole("ablage_nur_online", vorgabe.ablage_nur_online)),
        zusatz=[str(z) for z in zusatz],
        zeitlimit_min=float(hole("zeitlimit_min", vorgabe.zeitlimit_min)),
        sim_speichern=bool(hole("sim_speichern", vorgabe.sim_speichern)),
        ausfuehrung=ausfuehrung,
        hpc=hpc_einst,
    )


class LizenzFehler(ValueError):
    """Die Lizenzdatei fehlt oder ist nicht lesbar."""


def lies_lizenzdatei(datei: str | Path) -> list[tuple[str, int]]:
    """[(schluessel, plaetze), ...] aus der Lizenzdatei.

    Leere Zeilen und alles hinter # zaehlen nicht. Hinter dem Schluessel
    darf die Zahl der Rechnungen stehen, die er gleichzeitig tragen darf
    (Vorgabe 1), getrennt durch Leerzeichen, Tab, ; oder ,.
    """
    pfad = Path(datei)
    if not pfad.is_file():
        raise LizenzFehler(f"Lizenzdatei nicht gefunden: '{datei}'")
    eintraege = []
    for nr, zeile in enumerate(pfad.read_text(encoding="utf-8-sig", errors="replace")
                               .splitlines(), start=1):
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile:
            continue
        teile = [t for t in re.split(r"[\s;,]+", zeile) if t]
        schluessel = teile[0]
        plaetze = 1
        if len(teile) > 1:
            try:
                plaetze = int(teile[1])
            except ValueError:
                raise LizenzFehler(
                    f"Lizenzdatei Zeile {nr}: hinter dem Schluessel steht keine Zahl "
                    "(erwartet: SCHLUESSEL oder SCHLUESSEL ANZAHL)") from None
        if len(schluessel) < 6:
            raise LizenzFehler(f"Lizenzdatei Zeile {nr}: '{schluessel[:3]}...' ist zu kurz "
                               "fuer einen Schluessel")
        if plaetze < 1:
            continue
        eintraege.append((schluessel, plaetze))
    if not eintraege:
        raise LizenzFehler(f"Lizenzdatei '{datei}' enthaelt keinen Schluessel")
    return eintraege


def _lies_plaetze_still(datei: str) -> list[tuple[int, str]]:
    """Alle Plaetze [(nummer, schluessel), ...]; leer, wenn keine Datei."""
    if not datei:
        return []
    try:
        eintraege = lies_lizenzdatei(datei)
    except LizenzFehler:
        return []
    return [(nr, s) for nr, (s, n) in enumerate(eintraege, start=1) for _ in range(n)]


# Lizenzplaetze ueber Prozessgrenzen (19.11.2026): Mit Phis Framework ist
# jeder Kandidat ein eigener Python-Prozess (tools/dd_kandidat.py). Eine
# Warteschlange im Speicher kennt dann nur der eigene Prozess - zwei
# Kandidaten haetten denselben Schluessel genommen. Deshalb je Platz eine
# kleine Sperrdatei neben der Lizenzdatei (lizenz_plaetze/platz_01.lock ...),
# gesperrt mit einer Betriebssystem-Sperre, solange Star-CCM+ rechnet. Stuerzt
# ein Prozess ab, gibt das Betriebssystem die Sperre von selbst frei.
# In den Sperrdateien steht nichts - schon gar nicht der Schluessel.
PLATZ_ORDNER = "lizenz_plaetze"


def _sperren(pfad: Path):
    """Datei exklusiv sperren, ohne zu warten. Rueckgabe: offene Datei oder None."""
    try:
        f = open(pfad, "a+b")
    except OSError:
        return None
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def _freigeben(f) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        f.close()


def _platz_nehmen(einst: StarEinstellungen, abbrechen=lambda: False, warte_s: float = 2.0):
    """Einen freien Lizenzplatz nehmen; sind alle belegt, warten.
    Rueckgabe (Sperre, Nummer des Schluessels, Schluessel), None ohne
    Lizenzdatei, ANGEHALTEN wenn abgebrochen wurde."""
    plaetze = _lies_plaetze_still(einst.lizenz_datei)
    if not plaetze:
        return None
    ordner = Path(einst.lizenz_datei).parent / PLATZ_ORDNER
    try:
        ordner.mkdir(exist_ok=True)
    except OSError:
        return None
    while True:
        for i, (nummer, schluessel) in enumerate(plaetze, start=1):
            sperre = _sperren(ordner / f"platz_{i:02d}.lock")
            if sperre is not None:
                return sperre, nummer, schluessel
        if abbrechen():
            return ANGEHALTEN
        time.sleep(warte_s)


def ohne_lizenzangaben(zusatz: list[str]) -> list[str]:
    """zusatz ohne -power/-podkey .../-licpath ... (die kommen aus der Datei)."""
    rest, i = [], 0
    while i < len(zusatz):
        if zusatz[i] in ("-podkey", "-licpath"):
            i += 2
            continue
        if zusatz[i] != "-power":
            rest.append(zusatz[i])
        i += 1
    return rest


def mit_schluessel(einst: StarEinstellungen, schluessel: str) -> StarEinstellungen:
    """Die Einstellungen fuer eine Rechnung mit diesem Schluessel."""
    return replace(einst, zusatz=["-power", "-podkey", schluessel,
                                  "-licpath", einst.lizenzserver]
                   + ohne_lizenzangaben(list(einst.zusatz)))


def programm_finden(programm: str) -> str | None:
    """Voller Pfad zum Programm - oder None, wenn es nicht zu finden ist."""
    pfad = Path(programm)
    if pfad.is_file():
        return str(pfad.resolve())
    return shutil.which(programm)


def pruefe_einrichtung(einst: StarEinstellungen) -> list[str]:
    """Was fehlt, bevor ueberhaupt gerechnet werden kann. Leer = alles da."""
    probleme = []
    if einst.ausfuehrung == "hpc":
        return _pruefe_hpc(einst)
    if programm_finden(einst.programm) is None:
        probleme.append(
            f"Star-CCM+ nicht gefunden: '{einst.programm}'. In "
            "config/default.yaml unter starccm: programm den vollen Pfad "
            "zu starccm+ eintragen (Ordner star\\bin der Installation).")
    if not Path(einst.simdatei).is_file():
        probleme.append(
            f"Basis-Simulation nicht gefunden: '{einst.simdatei}'. Unter "
            "starccm: simdatei den Pfad zu basis.sim eintragen.")
    if not Path(einst.makro).is_file():
        probleme.append(f"Makro nicht gefunden: '{einst.makro}'.")
    if einst.kerne < 1:
        probleme.append(f"kerne muss mindestens 1 sein, steht auf {einst.kerne}.")
    if einst.lizenz_datei:
        try:
            plaetze = sum(n for _s, n in lies_lizenzdatei(einst.lizenz_datei))
            if einst.gleichzeitig > plaetze:
                probleme.append(
                    f"gleichzeitig {einst.gleichzeitig}, aber die Lizenzdatei hat nur "
                    f"{plaetze} Platz/Plaetze. Mehr Schluessel eintragen oder "
                    "starccm: gleichzeitig verkleinern (oder auf auto setzen).")
        except LizenzFehler as fehler:
            probleme.append(f"{fehler}. Unter starccm: lizenz_datei den Pfad "
                            "zur Datei mit den Schluesseln eintragen (nicht SharePoint).")
    vorhanden = os.cpu_count() or 0
    if einst.gleichzeitig > 1 and vorhanden and einst.gleichzeitig * einst.kerne > vorhanden:
        # Ueberbuchte Kerne machen jede Rechnung um ein Vielfaches langsamer,
        # nicht nur ein bisschen - Star-CCM+ wartet bei jedem Schritt auf den
        # langsamsten Prozess.
        probleme.append(
            f"gleichzeitig {einst.gleichzeitig} x kerne {einst.kerne} = "
            f"{einst.gleichzeitig * einst.kerne} Kerne, dieser Rechner hat {vorhanden}. "
            "In config/default.yaml unter starccm: gleichzeitig oder kerne verkleinern.")
    return probleme


def _pruefe_hpc(einst: StarEinstellungen) -> list[str]:
    """Wie pruefe_einrichtung, aber Star-CCM+ und die Kerne liegen auf dem HPC."""
    h = einst.hpc
    probleme = hpc_modul.pruefe(h)
    if not Path(einst.simdatei).is_file():
        probleme.append(f"Basis-Simulation nicht gefunden: '{einst.simdatei}'.")
    if not Path(einst.makro).is_file():
        probleme.append(f"Makro nicht gefunden: '{einst.makro}'.")
    if einst.lizenz_datei:
        try:
            lies_lizenzdatei(einst.lizenz_datei)
        except LizenzFehler as fehler:
            probleme.append(str(fehler))
    if einst.gleichzeitig * h.kerne > h.kerne_gesamt:
        probleme.append(
            f"gleichzeitig {einst.gleichzeitig} x hpc: kerne {h.kerne} = "
            f"{einst.gleichzeitig * h.kerne} Kerne, erlaubt sind hpc: kerne_gesamt "
            f"{h.kerne_gesamt}. Weniger gleichzeitig oder weniger Kerne je Rechnung.")
    return probleme


def befehl(einst: StarEinstellungen) -> list[str]:
    """Der Aufruf, so wie er an das Betriebssystem geht."""
    programm = programm_finden(einst.programm) or einst.programm
    return ([programm, "-batch", str(Path(einst.makro).resolve()),
             "-np", str(int(einst.kerne))]
            + list(einst.zusatz)
            + [str(Path(einst.simdatei).resolve())])


# Schalter, deren Wert nicht ins Protokoll gehoert: der Power-on-Demand-Key.
# star.log landet im Kandidatenordner und von dort u. U. in SharePoint.
GEHEIME_SCHALTER = ("-podkey",)
GESCHWAERZT = "***"


def geheimnisse(einst: StarEinstellungen) -> list[str]:
    """Die Werte hinter -podkey usw. aus den Zusatzangaben."""
    z = list(einst.zusatz)
    return [z[i + 1] for i, s in enumerate(z[:-1])
            if s in GEHEIME_SCHALTER and len(z[i + 1]) >= 6]


def schwaerzen(text: str, geheim: list[str]) -> str:
    for g in geheim:
        text = text.replace(g, GESCHWAERZT)
    return text


def _protokoll_schwaerzen(protokoll: Path, geheim: list[str]) -> None:
    """Den Key auch aus dem entfernen, was Star-CCM+ selbst ausgegeben hat."""
    if not geheim or not protokoll.exists():
        return
    try:
        text = protokoll.read_text(encoding="utf-8", errors="replace")
        neu = schwaerzen(text, geheim)
        if neu != text:
            protokoll.write_text(neu, encoding="utf-8")
    except OSError:
        pass


def _beende_baum(prozess: subprocess.Popen) -> None:
    """Beendet einen Prozess samt allem, was er gestartet hat."""
    if prozess.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(prozess.pid)],
                           capture_output=True)
        else:
            os.killpg(os.getpgid(prozess.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        prozess.kill()
    except OSError:
        pass
    try:
        prozess.wait(timeout=30)
    except subprocess.TimeoutExpired:
        pass


def _letzte_fse_zeile(protokoll: Path) -> str:
    """Die letzte Zeile, die das Makro selbst ins Protokoll geschrieben hat."""
    if not protokoll.exists():
        return ""
    zeilen = protokoll.read_text(encoding="utf-8", errors="replace").splitlines()
    eigene = [z.strip() for z in zeilen if "[FSE]" in z]
    if eigene:
        return eigene[-1]
    rest = [z.strip() for z in zeilen if z.strip()]
    return rest[-1] if rest else ""


def _schreibe_fehler(ordner: Path, grund: str) -> None:
    text = f"status = fehler\ngrund = {grund.replace(chr(10), ' ')}\n"
    zwischen = ordner / (ERGEBNISDATEI + ".tmp")
    zwischen.write_text(text, encoding="utf-8")
    ersetze_sicher(zwischen, ordner / ERGEBNISDATEI)


def lies_status(ordner: Path) -> tuple[str, str]:
    """(status, grund) aus ERGEBNIS.txt."""
    werte = {}
    pfad = ordner / ERGEBNISDATEI
    if not pfad.exists():
        return "fehlt", ""
    for zeile in pfad.read_text(encoding="utf-8", errors="replace").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if "=" in zeile:
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    return werte.get("status", ""), werte.get("grund", "")


KOPIE_BASIS = "basis_kopie.sim"


def rechne_fall(ordner: str | Path, einst: StarEinstellungen,
                melden=lambda _t: None,
                abbrechen=lambda: False) -> tuple[bool, str]:
    """Einen Kandidaten mit Star-CCM+ rechnen - siehe _rechne_fall.

    Rechnen mehrere gleichzeitig, bekommt jeder seine eigene Kopie der
    Basis-Simulation; sie wird danach wieder entfernt.
    """
    ordner = Path(ordner).resolve()
    platz = _platz_nehmen(einst, abbrechen)
    if einst.ausfuehrung == "hpc":
        if platz == ANGEHALTEN:
            return False, ANGEHALTEN
        if platz is None:
            geheim = geheimnisse(einst)
            return _rechne_fall_hpc(ordner, einst, geheim[0] if geheim else None,
                                    melden, abbrechen)
        sperre, nummer, schluessel = platz
        try:
            return _rechne_fall_hpc(ordner, einst, schluessel, melden, abbrechen,
                                    f"Lizenz: Schluessel {nummer} aus der Lizenzdatei")
        finally:
            _freigeben(sperre)
    if platz is None:
        return _rechne_fall_basis(ordner, einst, melden, abbrechen)
    if platz == ANGEHALTEN:
        return False, ANGEHALTEN
    sperre, nummer, schluessel = platz
    try:
        return _rechne_fall_basis(ordner, mit_schluessel(einst, schluessel), melden,
                                  abbrechen, f"Lizenz: Schluessel {nummer} aus der Lizenzdatei")
    finally:
        _freigeben(sperre)


def _rechne_fall_basis(ordner: Path, einst: StarEinstellungen,
                       melden=lambda _t: None, abbrechen=lambda: False,
                       lizenz_hinweis: str = "") -> tuple[bool, str]:
    """Eigene Kopie der Basis-Simulation, wenn mehrere gleichzeitig rechnen."""
    if einst.gleichzeitig <= 1 or not Path(einst.simdatei).is_file():
        return _rechne_fall(ordner, einst, melden, abbrechen, lizenz_hinweis)
    kopie = ordner / KOPIE_BASIS
    try:
        shutil.copyfile(einst.simdatei, kopie)
    except OSError as fehler:
        grund = f"Basis-Simulation liess sich nicht kopieren: {fehler}"
        _schreibe_fehler(ordner, grund)
        return False, grund
    try:
        return _rechne_fall(ordner, replace(einst, simdatei=str(kopie)), melden, abbrechen,
                            lizenz_hinweis)
    finally:
        for _ in range(10):              # Windows gibt die Datei manchmal verzoegert frei
            try:
                kopie.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(1.0)


def _rechne_fall_hpc(ordner: Path, einst: StarEinstellungen, schluessel: str | None,
                     melden=lambda _t: None, abbrechen=lambda: False,
                     lizenz_hinweis: str = "") -> tuple[bool, str]:
    """Einen Kandidaten auf dem HPC rechnen (fse_aero/hpc.py) und danach
    genau so auswerten wie eine Rechnung auf diesem Rechner."""
    ordner = Path(ordner).resolve()
    (ordner / ERGEBNISDATEI).unlink(missing_ok=True)
    (ordner / (ERGEBNISDATEI + ".tmp")).unlink(missing_ok=True)
    probleme = pruefe_einrichtung(einst)
    if probleme:
        _schreibe_fehler(ordner, probleme[0])
        return False, probleme[0]
    # Lizenzangaben gehen nicht als Argumente mit, sondern als .podkey (siehe hpc.py)
    ohne = replace(einst, zusatz=ohne_lizenzangaben(list(einst.zusatz)))
    ok, meldung = hpc_modul.rechne(ordner, ohne, schluessel, melden, abbrechen,
                                   lizenz_hinweis, schreibe_fehler=_schreibe_fehler)
    protokoll = ordner / PROTOKOLLDATEI
    _protokoll_schwaerzen(protokoll, [schluessel] if schluessel else [])
    if ok is not None:
        return ok, meldung
    status, grund = lies_status(ordner)
    if status == "fehlt":
        letzte = _letzte_fse_zeile(protokoll)
        grund = f"Star-CCM+ auf dem HPC ohne ERGEBNIS.txt beendet. Letzte Meldung: {letzte or '-'}"
        _schreibe_fehler(ordner, grund)
        return False, grund
    if status != "ok":
        return False, grund or f"status = {status}"
    return True, meldung


def _rechne_fall(ordner: Path, einst: StarEinstellungen,
                 melden=lambda _t: None,
                 abbrechen=lambda: False,
                 lizenz_hinweis: str = "") -> tuple[bool, str]:
    """Einen Kandidaten mit Star-CCM+ rechnen.

    Rueckgabe (ok, meldung). ok heisst: ERGEBNIS.txt liegt vor und sagt
    status = ok. In jedem anderen Fall liegt danach trotzdem eine
    ERGEBNIS.txt mit status = fehler und einem Grund im Ordner.
    """
    ordner = Path(ordner).resolve()
    (ordner / ERGEBNISDATEI).unlink(missing_ok=True)
    (ordner / (ERGEBNISDATEI + ".tmp")).unlink(missing_ok=True)

    probleme = pruefe_einrichtung(einst)
    if probleme:
        _schreibe_fehler(ordner, probleme[0])
        return False, probleme[0]

    umgebung = dict(os.environ)
    umgebung[UMGEBUNG_FALL] = str(ordner)
    umgebung[UMGEBUNG_SPEICHERN] = "1" if einst.sim_speichern else "0"

    protokoll = ordner / PROTOKOLLDATEI
    aufruf = befehl(einst)
    start = time.monotonic()
    zusatz = {}
    if sys.platform == "win32":
        zusatz["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        zusatz["start_new_session"] = True

    with open(protokoll, "w", encoding="utf-8", errors="replace") as log:
        log.write("Aufruf: " + schwaerzen(" ".join(aufruf), geheimnisse(einst)) + "\n")
        log.write(f"{UMGEBUNG_FALL}={ordner}\n")
        if lizenz_hinweis:
            log.write(lizenz_hinweis + "\n")
        log.write("\n")
        log.flush()
        try:
            prozess = subprocess.Popen(aufruf, cwd=str(ordner), env=umgebung,
                                       stdout=log, stderr=subprocess.STDOUT,
                                       **zusatz)
        except OSError as fehler:
            grund = f"Star-CCM+ liess sich nicht starten: {fehler}"
            _schreibe_fehler(ordner, grund)
            return False, grund

        grenze = start + 60.0 * float(einst.zeitlimit_min)
        abgebrochen = None
        while prozess.poll() is None:
            if abbrechen():
                abgebrochen = "angehalten"
                break
            if time.monotonic() > grenze:
                abgebrochen = f"Zeitlimit von {einst.zeitlimit_min:g} min erreicht"
                break
            time.sleep(1.0)
        if abgebrochen:
            _beende_baum(prozess)

    dauer = time.monotonic() - start
    _protokoll_schwaerzen(protokoll, geheimnisse(einst))
    if abgebrochen == "angehalten":
        (ordner / ERGEBNISDATEI).unlink(missing_ok=True)
        (ordner / (ERGEBNISDATEI + ".tmp")).unlink(missing_ok=True)
        return False, ANGEHALTEN
    if abgebrochen:
        grund = f"Star-CCM+ beendet: {abgebrochen}"
        _schreibe_fehler(ordner, grund)
        return False, grund

    status, grund = lies_status(ordner)
    if status == "fehlt":
        letzte = _letzte_fse_zeile(protokoll)
        grund = (f"Star-CCM+ ohne ERGEBNIS.txt beendet (Rueckgabewert "
                 f"{prozess.returncode}). Letzte Meldung: {letzte or '-'}")
        _schreibe_fehler(ordner, grund)
        return False, grund
    if status != "ok":
        return False, grund or f"status = {status}"
    return True, f"{dauer / 60.0:.1f} min"
