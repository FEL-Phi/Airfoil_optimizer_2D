"""
Einen Kandidaten auf dem HPC rechnen statt auf diesem Rechner (seit 20.11.2026).

Wozu
----
Der Sim-PC hat 4 Kerne, der HPC der Uni (masternode, Slurm) 192. Das
Werkzeug und Phis Framework bleiben auf dem Windows-Rechner; nur der
Star-CCM+-Schritt je Kandidat geht auf den HPC. So hat es Phi am 20.11.2026
beschrieben:

    1. Den kleinen Kandidatenordner (STEP, Uebersicht, Sweep-Angaben) per
       scp auf den HPC schieben.
    2. Dort mit sbatch einen Job starten. Der Job kopiert die Basis-Sim,
       laesst Star-CCM+ mit dem Makro FseFall.java rechnen und loescht die
       .sim danach wieder (keine Sim-Dateien auf dem HPC, er ist fast voll).
    3. Warten, bis Slurm fertig meldet.
    4. Nur die Ergebnisse zurueckholen: ERGEBNIS.txt, Verlaeufe, Wandtabellen,
       Bilder, star.log. Keine .sim (ausser starccm: sim_speichern = true).
    5. Den Ordner auf dem HPC loeschen.

Was man dafuer braucht
----------------------
- ssh und scp. Windows 10/11 bringt beides mit (C:\\Windows\\System32\\OpenSSH).
- Anmeldung OHNE Passwort ueber einen SSH-Schluessel. Das richtet
  tools/hpc_einrichten.py einmal ein. Das Werkzeug fragt nie nach einem
  Passwort und speichert keins.
- In config/default.yaml: starccm: ausfuehrung: hpc und den Abschnitt hpc:.

Der Lizenzschluessel
--------------------
Er steht NIE im Jobskript und nie in einer Datei, die zurueckkommt. Das
Werkzeug schickt ihn verschluesselt ueber ssh in die Datei .podkey im
Kandidatenordner auf dem HPC (nur fuer den eigenen Benutzer lesbar). Der Job
liest sie beim Start und loescht sie sofort. Was Star-CCM+ davon ins
Protokoll schreibt, schwaerzt der Job, bevor die Datei zurueckkommt.
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

# Dateinamen wie in starccm.py (dort nicht importierbar - Kreis)
ERGEBNISDATEI = "ERGEBNIS.txt"
PROTOKOLLDATEI = "star.log"
JOBDATEI = "hpc_job.sh"
JOB_PROTOKOLL = "hpc_slurm.log"      # Ausgabe von Slurm selbst
HPC_PROTOKOLL = "hpc.log"            # was das Werkzeug je Kandidat mit dem HPC gemacht hat
FERTIG = "FERTIG_HPC"                # legt der Job als Letztes an (Rueckgabewert von Star)
KEYDATEI = ".podkey"
ANGEHALTEN = "angehalten"


@dataclass
class HpcEinstellungen:
    """Alles aus config/default.yaml, Abschnitt hpc:."""

    rechner: str = "192.168.5.15"      # masternode im Uni-Netz
    benutzer: str = ""                 # Anmeldename auf dem HPC
    # Voller Pfad zu starccm+ auf dem HPC (Ordner star/bin der Installation).
    # tools/hpc_einrichten.py sucht ihn und traegt ihn ein.
    programm: str = ""
    ordner: str = "fse_ml"             # Arbeitsordner im Home auf dem HPC
    kerne: int = 32                    # je Rechnung (Slurm --ntasks)
    kerne_gesamt: int = 160            # so viele Kerne duerfen alle Rechnungen zusammen nutzen
    partition: str = ""                # leer = Standard-Partition
    mpi: str = "openmpi"               # wie in Phis job.ssh
    batchsystem: str = "slurm"         # starccm+ -batchsystem ...; leer = weglassen
    # Wie der Job startet (23.11.2026): "slurm" = sbatch/squeue/scancel;
    # "direkt" = ohne Slurm per ssh auf dem HPC selbst (nohup/setsid, Zeitlimit
    # mit timeout, Abbruch mit kill). Fuer die Zeit, in der Slurm aus ist und
    # niemand es wieder starten kann. Vor dem Start wird gewartet, bis genug
    # Kerne frei sind (Last nach /proc/loadavg), damit andere nicht leiden.
    start: str = "slurm"
    # Nur ohne Slurm: auf welchem Rechenknoten (Name, z. B. node01) Star-CCM+
    # laufen soll - vom Anmelderechner aus per ssh. Leer = direkt auf dem
    # Anmelderechner (masternode). Das Home muss dort dasselbe sein (NFS).
    knoten: str = ""
    zusatz: list[str] = field(default_factory=list)   # z. B. ["-mesa"] falls Bilder fehlen
    ssh: str = "ssh"
    scp: str = "scp"
    schluessel: str = ""               # privater SSH-Schluessel; leer = Standard (~/.ssh/id_ed25519)
    abfrage_s: float = 20.0            # so oft fragt das Werkzeug nach dem Stand
    warteschlange_max_h: float = 24.0  # laenger in der Warteschlange = abbrechen
    verbindung_max_min: float = 20.0   # so lange darf die Verbindung am Stueck weg sein

    @property
    def ziel(self) -> str:
        return f"{self.benutzer}@{self.rechner}" if self.benutzer else self.rechner


def aus_config(cfg) -> HpcEinstellungen:
    v = HpcEinstellungen()

    def hole(name, ersatz):
        wert = cfg.get(f"hpc.{name}", ersatz)
        return ersatz if wert is None else wert

    zusatz = hole("zusatz", []) or []
    if isinstance(zusatz, str):
        zusatz = zusatz.split()
    return HpcEinstellungen(
        rechner=str(hole("rechner", v.rechner)).strip(),
        benutzer=str(hole("benutzer", v.benutzer)).strip(),
        programm=str(hole("programm", v.programm)).strip(),
        ordner=str(hole("ordner", v.ordner)).strip().strip("/") or v.ordner,
        kerne=max(1, int(hole("kerne", v.kerne))),
        kerne_gesamt=max(1, int(hole("kerne_gesamt", v.kerne_gesamt))),
        partition=str(hole("partition", v.partition)).strip(),
        mpi=str(hole("mpi", v.mpi)).strip(),
        batchsystem=str(hole("batchsystem", v.batchsystem)).strip(),
        start=(str(hole("start", v.start)).strip().lower() or "slurm"),
        knoten=str(hole("knoten", v.knoten)).strip(),
        zusatz=[str(z) for z in zusatz],
        ssh=str(hole("ssh", v.ssh)).strip() or "ssh",
        scp=str(hole("scp", v.scp)).strip() or "scp",
        schluessel=str(hole("schluessel", v.schluessel)).strip(),
        abfrage_s=float(hole("abfrage_s", v.abfrage_s)),
        warteschlange_max_h=float(hole("warteschlange_max_h", v.warteschlange_max_h)),
        verbindung_max_min=float(hole("verbindung_max_min", v.verbindung_max_min)),
    )


# ----------------------------------------------------------------------
# ssh und scp
# ----------------------------------------------------------------------

class VerbindungsFehler(RuntimeError):
    """ssh/scp hat nicht geklappt (Netz, Anmeldung, Rechner aus)."""


def programm(name: str) -> str | None:
    """ssh/scp finden - unter Windows auch dort, wo OpenSSH liegt."""
    p = Path(name)
    if p.is_file():
        return str(p)
    gefunden = shutil.which(name)
    if gefunden:
        return gefunden
    if os.name == "nt":
        kandidat = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / (name + ".exe")
        if kandidat.is_file():
            return str(kandidat)
    return None


def _optionen(h: HpcEinstellungen) -> list[str]:
    o = ["-o", "BatchMode=yes",              # nie nach einem Passwort fragen
         "-o", "ConnectTimeout=20",
         "-o", "ServerAliveInterval=30",
         "-o", "StrictHostKeyChecking=accept-new"]
    if h.schluessel:
        o += ["-i", h.schluessel]
    return o


def _still() -> dict:
    """Unter Windows kein schwarzes Fenster je Aufruf (das AeroTool laeuft ohne Konsole)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _start_programm(h: HpcEinstellungen, welches: str) -> list[str]:
    """ssh/scp als Aufrufliste. Eine .py-Attrappe (Pruefungen) laeuft mit Python."""
    pfad = programm(getattr(h, welches)) or getattr(h, welches)
    if pfad.endswith(".py"):
        return [sys.executable, pfad]
    return [pfad]


def ssh(h: HpcEinstellungen, befehl: str, eingabe: str | None = None,
        zeit_s: float = 120.0) -> subprocess.CompletedProcess:
    """Einen Befehl auf dem HPC ausfuehren (im Home-Ordner)."""
    aufruf = _start_programm(h, "ssh") + _optionen(h) + [h.ziel, befehl]
    try:
        return subprocess.run(aufruf, input=eingabe, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=zeit_s, **_still())
    except (OSError, subprocess.TimeoutExpired) as fehler:
        raise VerbindungsFehler(f"ssh: {fehler}") from fehler


def ssh_ok(h: HpcEinstellungen, befehl: str, eingabe: str | None = None,
           zeit_s: float = 120.0, versuche: int = 3) -> str:
    """Wie ssh, aber ein Fehler wird zweimal wiederholt und dann gemeldet."""
    letzter = ""
    for versuch in range(versuche):
        try:
            r = ssh(h, befehl, eingabe, zeit_s)
        except VerbindungsFehler as fehler:
            letzter = str(fehler)
        else:
            if r.returncode == 0:
                return r.stdout
            letzter = (r.stderr or r.stdout).strip()[-400:] or f"Rueckgabewert {r.returncode}"
            if r.returncode != 255:          # 255 = ssh selbst; sonst hat der Befehl versagt
                break
        if versuch + 1 < versuche:
            time.sleep(5.0)
    raise VerbindungsFehler(letzter)


def scp(h: HpcEinstellungen, quelle: str, ziel: str, cwd: Path,
        zeit_s: float = 900.0, versuche: int = 3) -> None:
    """Dateien kopieren. Entfernte Pfade schreibt man als 'HPC:pfad'."""
    def wandeln(p: str) -> str:
        return h.ziel + ":" + p[4:] if p.startswith("HPC:") else p
    aufruf = (_start_programm(h, "scp") + ["-r", "-q", "-p"] + _optionen(h)
              + [wandeln(quelle), wandeln(ziel)])
    letzter = ""
    for versuch in range(versuche):
        try:
            r = subprocess.run(aufruf, cwd=str(cwd), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=zeit_s, **_still())
        except (OSError, subprocess.TimeoutExpired) as fehler:
            letzter = f"scp: {fehler}"
        else:
            if r.returncode == 0:
                return
            letzter = (r.stderr or r.stdout).strip()[-400:] or f"Rueckgabewert {r.returncode}"
        if versuch + 1 < versuche:
            time.sleep(5.0)
    raise VerbindungsFehler(letzter)


# ----------------------------------------------------------------------
# Vorbereitung
# ----------------------------------------------------------------------

def pruefe(h: HpcEinstellungen) -> list[str]:
    """Was in der Konfiguration fehlt. Leer = alles eingetragen."""
    p = []
    if not h.rechner:
        p.append("hpc: rechner fehlt in config/default.yaml (z. B. 192.168.5.15).")
    if not h.benutzer:
        p.append("hpc: benutzer fehlt in config/default.yaml - erst tools/hpc_einrichten.py ausfuehren.")
    if not h.programm:
        p.append("hpc: programm (Pfad zu starccm+ auf dem HPC) fehlt - "
                 "tools/hpc_einrichten.py sucht und traegt ihn ein.")
    for welches in ("ssh", "scp"):
        if programm(getattr(h, welches)) is None:
            p.append(f"{welches} nicht gefunden ('{getattr(h, welches)}'). Unter Windows: "
                     "Einstellungen > Apps > Optionale Features > OpenSSH-Client.")
    return p


def _md5(datei: Path) -> str:
    m = hashlib.md5()
    with open(datei, "rb") as f:
        for stueck in iter(lambda: f.read(1 << 20), b""):
            m.update(stueck)
    return m.hexdigest()


def _sauber(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_") or "x"


def entfernter_name(ordner: Path) -> str:
    """Eindeutiger Ordnername auf dem HPC: Lauf_Kandidat_Pruefsumme des Pfads."""
    kurz = hashlib.sha1(str(ordner.resolve()).encode("utf-8")).hexdigest()[:8]
    return _sauber(f"{ordner.parent.name[-40:]}_{ordner.name}")[:90] + "_" + kurz


def bereitstellen(h: HpcEinstellungen, datei: Path, unterordner: str) -> str:
    """Basis-Sim bzw. Makro einmal auf den HPC legen (je Inhalt nur einmal).
    Rueckgabe: Pfad relativ zum Home auf dem HPC."""
    name = f"{_md5(datei)[:12]}_{_sauber(datei.name)}"
    ziel = f"{h.ordner}/{unterordner}/{name}"
    vorhanden = ssh_ok(h, f"mkdir -p '{h.ordner}/{unterordner}' && "
                          f"(test -s '{ziel}' && echo JA || echo NEIN)").strip()
    if vorhanden.endswith("JA"):
        return ziel
    zwischen = f"{ziel}.hoch_{os.getpid()}_{int(time.time())}"
    scp(h, datei.name, "HPC:" + zwischen, cwd=datei.parent)
    # umbenennen ist atomar: laden zwei Kandidaten gleichzeitig hoch, gewinnt einer
    ssh_ok(h, f"mv -f '{zwischen}' '{ziel}'")
    return ziel


def _zeit(minuten: float) -> str:
    gesamt = int(round(minuten))
    return f"{gesamt // 60:02d}:{gesamt % 60:02d}:00"


def jobskript(h: HpcEinstellungen, *, name: str, basis: str, makro: str,
              zeitlimit_min: float, lizenzserver: str, sim_speichern: bool,
              zusatz: list[str]) -> str:
    """Das Slurm-Jobskript (bash). Der Schluessel steht hier nicht drin."""
    def q(t: str) -> str:
        return "'" + str(t).replace("'", "'\"'\"'") + "'"

    zeilen = [
        "#!/bin/bash",
        f"#SBATCH --job-name=fse_{name[-20:]}",
        f"#SBATCH --ntasks={int(h.kerne)}",
        # eine Rechnung bleibt auf EINEM Knoten (2 x 96 Kerne): kleine 2D-Faelle
        # werden langsamer, wenn ihre Teile ueber das Netzwerk reden muessen
        "#SBATCH --nodes=1",
        "#SBATCH --cpus-per-task=1",
        f"#SBATCH --time={_zeit(zeitlimit_min + 5)}",
        f"#SBATCH --output={JOB_PROTOKOLL}",
    ]
    if h.partition:
        zeilen.append(f"#SBATCH --partition={h.partition}")
    direkt = h.start == "direkt"
    star_args = ["-batch", '"$HOME"/' + q(makro), "-np", '"$NP"']
    if h.batchsystem and not direkt:
        star_args += ["-batchsystem", q(h.batchsystem)]
    if h.mpi:
        star_args += ["-mpi", q(h.mpi)]
    star_args += ['"${LIZ[@]}"'] + [q(z) for z in list(zusatz) + list(h.zusatz)]
    star_args += ["basis_kopie.sim"]
    zeilen += [
        f"# Von fse-aero erzeugt am {datetime.now():%d.%m.%Y %H:%M}.",
        "# Der Lizenzschluessel steht NICHT hier: er kommt als .podkey und wird sofort geloescht.",
        'cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1',
        'export FSE_FALL="$PWD"',
        f"export FSE_SIM_SPEICHERN={1 if sim_speichern else 0}",
        'NP="${SLURM_NTASKS:-' + str(int(h.kerne)) + '}"',
        'KEY=""',
        f"if [ -f {KEYDATEI} ]; then KEY=$(head -n 1 {KEYDATEI} | tr -d '\\r\\n '); "
        f"rm -f {KEYDATEI}; fi",
        "LIZ=()",
        f'if [ -n "$KEY" ]; then LIZ=(-power -podkey "$KEY" -licpath {q(lizenzserver)}); fi',
        'echo "[FSE] HPC: Job ${SLURM_JOB_ID:-direkt $$} auf $(hostname), $NP Kerne, Start $(date)"',
        'if ! cp "$HOME"/' + q(basis) + " basis_kopie.sim; then",
        f'  printf "status = fehler\\ngrund = Basis-Sim auf dem HPC fehlt: %s\\n" {q(basis)} > {ERGEBNISDATEI}',
        f"  echo 1 > {FERTIG}; exit 1",
        "fi",
        # ohne Slurm setzt niemand das Zeitlimit durch - dann timeout (coreutils)
        (f"timeout --signal=TERM --kill-after=120 {int(round(zeitlimit_min + 5))}m " if direkt else "")
        + q(h.programm) + " " + " ".join(star_args) + f" > {PROTOKOLLDATEI} 2>&1",
        "RC=$?",
        "rm -f basis_kopie.sim basis_kopie.sim~",
        '[ "$FSE_SIM_SPEICHERN" = "1" ] || rm -f -- *.sim *.sim~',
        "# Was Star-CCM+ vom Schluessel ausgibt, schwaerzen, bevor die Datei zurueckgeht",
        'if [ -n "$KEY" ]; then',
        "  ESC=$(printf '%s' \"$KEY\" | sed 's/[][\\.*^$|/&]/\\\\&/g')",
        f'  sed -i "s|$ESC|***|g" {PROTOKOLLDATEI} 2>/dev/null',
        "fi",
        'echo "[FSE] HPC: Ende $(date), Rueckgabewert $RC"',
        f'echo "$RC" > {FERTIG}',
        "",
    ]
    return "\n".join(zeilen)


# ----------------------------------------------------------------------
# Einen Kandidaten rechnen
# ----------------------------------------------------------------------

def _job_nummer(ausgabe: str) -> str | None:
    m = re.search(r"(\d+)", ausgabe or "")
    return m.group(1) if m else None


def auf_knoten(h: HpcEinstellungen, befehl: str) -> str:
    """Ohne Slurm mit Rechenknoten: den Befehl vom Anmelderechner aus per ssh
    auf dem Knoten ausfuehren (ssh dort ohne Passwort, wie fuer MPI ueblich)."""
    if h.start != "direkt" or not h.knoten:
        return befehl
    return (f"ssh -o BatchMode=yes -o ConnectTimeout=20 {shlex.quote(h.knoten)} "
            f"{shlex.quote(befehl)}")


def _stand(h: HpcEinstellungen, job: str, entfernt: str) -> tuple[str, bool]:
    """(Slurm-Zustand oder '', FERTIG-Datei da?) mit einem einzigen ssh-Aufruf.
    Ohne Slurm (start direkt): RUNNING, solange der Prozess lebt."""
    if h.start == "direkt":
        abfrage = auf_knoten(h, f"if kill -0 {int(job)} 2>/dev/null; then echo RUNNING; "
                                "else echo __ENDE__; fi") + "; "
    else:
        abfrage = f"squeue -h -j {job} -o %T 2>/dev/null; "
    r = ssh(h, abfrage + f"test -f '{entfernt}/{FERTIG}' && echo __FERTIG__", zeit_s=60)
    if r.returncode == 255:
        raise VerbindungsFehler((r.stderr or "").strip()[-300:])
    zeilen = [z.strip() for z in (r.stdout or "").splitlines() if z.strip()]
    fertig = "__FERTIG__" in zeilen
    if h.start == "direkt":
        if "RUNNING" not in zeilen and "__ENDE__" not in zeilen:
            # Knoten hat nicht geantwortet - nicht als "fertig" deuten
            raise VerbindungsFehler(f"{h.knoten or h.rechner} antwortet nicht: "
                                    + ((r.stderr or "").strip()[-200:] or "keine Ausgabe"))
        return ("RUNNING" if "RUNNING" in zeilen else ""), fertig
    zustand = next((z for z in zeilen if z != "__FERTIG__"), "")
    return zustand, fertig


def _abbrechen(h: HpcEinstellungen, job: str) -> None:
    """Job beenden: scancel bzw. (ohne Slurm) die ganze Prozessgruppe."""
    try:
        if h.start == "direkt":
            # ganze Sitzung (setsid): timeout legt eine eigene Prozessgruppe an,
            # deshalb pkill -s statt nur kill auf die Gruppe
            j = int(job)
            ssh(h, auf_knoten(h, f"pkill -TERM -s {j} 2>/dev/null; kill -TERM -- -{j} 2>/dev/null; "
                                 f"sleep 5; pkill -KILL -s {j} 2>/dev/null; "
                                 f"kill -KILL -- -{j} 2>/dev/null; true"), zeit_s=60)
        else:
            ssh(h, f"scancel {job}", zeit_s=60)
    except VerbindungsFehler:
        pass


_START_SPERRE = threading.Lock()
_FRISCH: list[tuple[float, int]] = []       # (Startzeit, Kerne) eigener Starts, die die Last noch nicht zeigt
_FRISCH_S = 120.0                           # so lange hinkt die 1-min-Last hinterher


def _platz_abwarten(h: HpcEinstellungen, melden, abbrechen, name: str) -> bool:
    """Ohne Slurm: warten, bis auf dem HPC genug Kerne frei sind (1-min-Last
    + eigene Kerne <= 95 % von nproc). False = abgebrochen oder zu lange."""
    start = time.monotonic()
    gemeldet = False
    while True:
        if abbrechen():
            return False
        try:
            aus = ssh_ok(h, auf_knoten(h, "nproc; cut -d' ' -f1 /proc/loadavg"), zeit_s=60).split()
            kerne, last = int(aus[0]), float(aus[1])
        except (VerbindungsFehler, ValueError, IndexError):
            return True                      # nicht messbar - nicht blockieren
        if h.kerne > 0.95 * kerne:
            raise VerbindungsFehler(
                f"{h.knoten or h.rechner} hat nur {kerne} Kerne, eingestellt sind {h.kerne} je "
                f"Rechnung - in HPC_einrichten.bat weniger Kerne je Rechnung eintragen "
                f"oder einen Rechenknoten waehlen")
        with _START_SPERRE:
            jetzt = time.monotonic()
            _FRISCH[:] = [(t, k) for t, k in _FRISCH if jetzt - t < _FRISCH_S]
            frisch = sum(k for _t, k in _FRISCH)
            if last + frisch + h.kerne <= 0.95 * kerne:
                _FRISCH.append((jetzt, h.kerne))
                return True
        if not gemeldet:
            melden(f"{name}: HPC ausgelastet (Last {last:.0f} von {kerne} Kernen) - warte")
            gemeldet = True
        if time.monotonic() - start > 3600 * h.warteschlange_max_h:
            return False
        # in kleinen Schritten schlafen, damit Anhalten schnell greift
        bis = time.monotonic() + max(h.abfrage_s, 30.0 if h.abfrage_s >= 1 else h.abfrage_s)
        while time.monotonic() < bis:
            if abbrechen():
                return False
            time.sleep(min(1.0, max(h.abfrage_s, 0.1)))


def _aufraeumen(h: HpcEinstellungen, entfernt: str) -> None:
    try:
        ssh(h, f"rm -rf -- '{entfernt}'", zeit_s=120)
    except VerbindungsFehler:
        pass


def _abholen(h: HpcEinstellungen, entfernt: str, ordner: Path) -> None:
    """Den Ordner vom HPC holen und seinen Inhalt in den Kandidatenordner legen."""
    zwischen = ordner.parent / f".hpc_{ordner.name}"
    shutil.rmtree(zwischen, ignore_errors=True)
    scp(h, "HPC:" + entfernt, zwischen.name, cwd=ordner.parent, zeit_s=1800)
    try:
        for quelle in zwischen.rglob("*"):
            if quelle.is_dir() or quelle.name in (KEYDATEI, "basis_kopie.sim", HPC_PROTOKOLL):
                continue
            ziel = ordner / quelle.relative_to(zwischen)
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(quelle, ziel)
    finally:
        shutil.rmtree(zwischen, ignore_errors=True)


def rechne(ordner: Path, einst, schluessel: str | None, melden=lambda _t: None,
           abbrechen=lambda: False, lizenz_hinweis: str = "",
           schreibe_fehler=None) -> tuple[bool, str] | tuple[None, str]:
    """Einen Kandidaten auf dem HPC rechnen.

    einst ist starccm.StarEinstellungen (mit einst.hpc). Rueckgabe wie
    starccm._rechne_fall: (True, Dauer), (False, Grund) oder (False, ANGEHALTEN).
    Die ERGEBNIS.txt liegt danach im lokalen Ordner (bei Fehlern schreibt
    schreibe_fehler eine).
    """
    h: HpcEinstellungen = einst.hpc
    start = time.monotonic()
    entfernt = f"{h.ordner}/laeufe/{entfernter_name(ordner)}"
    protokoll = ordner / HPC_PROTOKOLL
    job = None

    def melde_protokoll(text: str) -> None:
        try:
            with open(protokoll, "a", encoding="utf-8") as f:
                f.write(f"[FSE] {datetime.now():%H:%M:%S} {text}\n")
        except OSError:
            pass

    try:
        protokoll.write_text(f"HPC {h.ziel}, Ordner ~/{entfernt}\n"
                             + (lizenz_hinweis + "\n" if lizenz_hinweis else ""),
                             encoding="utf-8")
        # 1. Basis-Sim und Makro (nur einmal je Inhalt), dann der Kandidat
        basis = bereitstellen(h, Path(einst.simdatei), "_basis")
        makro = bereitstellen(h, Path(einst.makro), "_makro")
        (ordner / JOBDATEI).write_text(
            jobskript(h, name=ordner.name, basis=basis, makro=makro,
                      zeitlimit_min=einst.zeitlimit_min, lizenzserver=einst.lizenzserver,
                      sim_speichern=einst.sim_speichern, zusatz=einst.zusatz),
            encoding="utf-8", newline="\n")
        ssh_ok(h, f"rm -rf -- '{entfernt}' && mkdir -p '{h.ordner}/laeufe'")
        scp(h, ordner.name, "HPC:" + entfernt, cwd=ordner.parent)
        if schluessel:
            ssh_ok(h, f"umask 077; cat > '{entfernt}/{KEYDATEI}'", eingabe=schluessel + "\n")
        # 2. Job abschicken
        if h.start == "direkt":
            # ohne Slurm: erst warten, bis Kerne frei sind, dann im Hintergrund
            # starten (eigene Prozessgruppe, damit Anhalten alles beendet)
            if not _platz_abwarten(h, melden, abbrechen, ordner.name):
                _aufraeumen(h, entfernt)
                if abbrechen():
                    return False, ANGEHALTEN
                raise VerbindungsFehler(f"HPC laenger als {h.warteschlange_max_h:g} h ausgelastet")
            aus = ssh_ok(h, auf_knoten(h, f"cd '{entfernt}' && (setsid nohup bash {JOBDATEI} > "
                                          f"{JOB_PROTOKOLL} 2>&1 < /dev/null & echo $!)"))
            job = _job_nummer(aus)
            if job is None:
                raise VerbindungsFehler(f"Start ohne Slurm gab keine Prozessnummer: {aus.strip()[:200]}")
            melden(f"{ordner.name}: HPC ohne Slurm gestartet auf {h.knoten or h.rechner} "
                   f"(Prozess {job}, {h.kerne} Kerne)")
            melde_protokoll(f"ohne Slurm gestartet, Prozess {job}")
        else:
            aus = ssh_ok(h, f"cd '{entfernt}' && sbatch --parsable {JOBDATEI}")
            job = _job_nummer(aus)
            if job is None:
                raise VerbindungsFehler(f"sbatch gab keine Jobnummer zurueck: {aus.strip()[:200]}")
            melden(f"{ordner.name}: HPC-Job {job} abgeschickt")
            melde_protokoll(f"HPC-Job {job} abgeschickt")
    except VerbindungsFehler as fehler:
        if job is None:
            _aufraeumen(h, entfernt)
        grund = f"HPC: {fehler}"
        schreibe_fehler(ordner, grund)
        return False, grund

    # 3. Warten
    zustand_vorher = ""
    eingereiht = time.monotonic()
    laeuft_seit = None
    weg_seit = None
    while True:
        if abbrechen():
            _abbrechen(h, job)
            _aufraeumen(h, entfernt)
            return False, ANGEHALTEN
        try:
            zustand, fertig = _stand(h, job, entfernt)
            weg_seit = None
        except VerbindungsFehler as fehler:
            weg_seit = weg_seit or time.monotonic()
            if time.monotonic() - weg_seit > 60 * h.verbindung_max_min:
                grund = (f"HPC seit {h.verbindung_max_min:g} min nicht erreichbar ({fehler}). "
                         f"Job {job} laeuft dort evtl. weiter.")
                schreibe_fehler(ordner, grund)
                return False, grund
            time.sleep(h.abfrage_s)
            continue
        if zustand and zustand != zustand_vorher:
            melden(f"{ordner.name}: HPC-Job {job} {zustand}")
            melde_protokoll(("Prozess: " if h.start == "direkt" else "Slurm: ") + zustand)
            zustand_vorher = zustand
        if zustand == "RUNNING" and laeuft_seit is None:
            laeuft_seit = time.monotonic()
        if fertig or not zustand:
            break                                   # Job ist durch (oder verschwunden)
        if zustand == "PENDING" and time.monotonic() - eingereiht > 3600 * h.warteschlange_max_h:
            _abbrechen(h, job)
            _aufraeumen(h, entfernt)
            grund = f"HPC-Job {job} wartete laenger als {h.warteschlange_max_h:g} h"
            schreibe_fehler(ordner, grund)
            return False, grund
        time.sleep(h.abfrage_s)

    # 4. Ergebnisse holen, 5. aufraeumen
    try:
        _abholen(h, entfernt, ordner)
    except VerbindungsFehler as fehler:
        grund = f"HPC: Ergebnisse nicht abholbar ({fehler}). Sie liegen noch in ~/{entfernt}."
        schreibe_fehler(ordner, grund)
        return False, grund
    _aufraeumen(h, entfernt)
    (ordner / FERTIG).unlink(missing_ok=True)
    melde_protokoll(f"Ergebnisse geholt, Ordner auf dem HPC geloescht "
                    f"({(time.monotonic() - start) / 60:.1f} min gesamt"
                    + (f", davon {(time.monotonic() - laeuft_seit) / 60:.1f} min gerechnet"
                       if laeuft_seit else "") + ")")
    return None, f"{(time.monotonic() - start) / 60:.1f} min (HPC-Job {job})"
