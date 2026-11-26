"""Pruefung: Rechnen auf dem HPC (fse_aero/hpc.py) - gegen eine Attrappe.

Die Attrappe spielt den HPC auf diesem Rechner nach: ssh und scp sind kleine
Python-Programme, die in einen Ordner "home" statt auf den echten HPC
arbeiten; sbatch, squeue und scancel sind Shell-Skripte, starccm+ schreibt
eine ERGEBNIS.txt, ein Bild, eine .sim und gibt (wie das echte Star-CCM+)
seine Kommandozeile samt Lizenzschluessel aus.

Geprueft wird: Jobskript ohne Schluessel, ganzer Ablauf hin und zurueck,
Schluessel geschwaerzt, keine .sim zurueck, HPC-Ordner geloescht, Basis-Sim
nur einmal hochgeladen, Fehler, Anhalten, mehrere gleichzeitig, Netz weg.

Braucht bash (unter Windows uebersprungen - der echte Test ist dort
tools/hpc_einrichten.py mit dem echten HPC).
"""
import os
import shutil
import stat
import subprocess
import re
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import config, hpc, starccm  # noqa: E402

ergebnisse = []
SCHLUESSEL = "ABCD-EFGH-1234-5678"


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


FAKE_SSH = r'''
import os, subprocess, sys
a = sys.argv[1:]
i = 0
while i < len(a) and a[i].startswith("-"):
    i += 2 if a[i] in ("-o", "-i", "-p", "-l") else 1
host, befehl = a[i], " ".join(a[i + 1:])
if os.environ.get("FAKE_SSH_FAIL"):
    sys.stderr.write("ssh: connect to host " + host + ": Connection timed out\n")
    sys.exit(255)
home = os.environ["FAKE_HPC_HOME"]
env = dict(os.environ, HOME=home, PATH=os.environ["FAKE_HPC_BIN"] + os.pathsep + os.environ["PATH"])
sys.exit(subprocess.call(["bash", "-c", befehl], cwd=home, env=env))
'''

FAKE_SCP = r'''
import os, shutil, sys
a = sys.argv[1:]
i, frei = 0, []
while i < len(a):
    if a[i] in ("-o", "-i", "-P"):
        i += 2; continue
    if a[i].startswith("-"):
        i += 1; continue
    frei.append(a[i]); i += 1
if os.environ.get("FAKE_SSH_FAIL"):
    sys.stderr.write("ssh: connect to host: Connection timed out\n"); sys.exit(255)
home = os.environ["FAKE_HPC_HOME"]
def pfad(p):
    if "@" in p and ":" in p.split("@", 1)[1]:
        return os.path.join(home, p.split(":", 1)[1])
    return p
q, z = pfad(frei[0]), pfad(frei[1])
if not os.path.exists(q):
    sys.stderr.write("scp: " + frei[0] + ": No such file or directory\n"); sys.exit(1)
if os.path.isdir(z):
    z = os.path.join(z, os.path.basename(q.rstrip("/")))
if os.path.isdir(q):
    shutil.copytree(q, z)
else:
    shutil.copy2(q, z)
'''

FAKE_SBATCH = r'''#!/bin/bash
skript="${@: -1}"
n=$(grep -o -- '--ntasks=[0-9]*' "$skript" | cut -d= -f2)
aus=$(grep -o -- '--output=[^ ]*' "$skript" | cut -d= -f2)
mkdir -p "$HOME/.jobs"
nr=$(( $(ls "$HOME/.jobs" | wc -l) + 4100 ))
SLURM_SUBMIT_DIR="$PWD" SLURM_NTASKS="$n" SLURM_JOB_ID="$nr" setsid bash "$skript" > "${aus:-slurm.out}" 2>&1 < /dev/null &
echo $! > "$HOME/.jobs/$nr"
echo "$nr"
'''

FAKE_SQUEUE = r'''#!/bin/bash
nr=""
while [ $# -gt 0 ]; do case "$1" in -j) nr="$2"; shift 2;; *) shift;; esac; done
pid=$(cat "$HOME/.jobs/$nr" 2>/dev/null) || exit 0
if kill -0 "$pid" 2>/dev/null; then echo RUNNING; fi
'''

FAKE_SCANCEL = r'''#!/bin/bash
pid=$(cat "$HOME/.jobs/$1" 2>/dev/null) && kill -- -"$pid" 2>/dev/null
exit 0
'''

FAKE_KNOTEN_SSH = r'''#!/bin/bash
# ssh vom Anmelderechner zum Rechenknoten (ohne Slurm, hpc: knoten:)
while [ $# -gt 0 ]; do case "$1" in -o) shift 2;; -*) shift;; *) break;; esac; done
knoten="$1"; shift
echo "$knoten" >> "$HOME/.knoten_log"
[ -n "$FAKE_KNOTEN_FAIL" ] && { echo "ssh: connect to host $knoten: No route to host" >&2; exit 255; }
cd "$HOME" && exec bash -c "$*"
'''

FAKE_STAR = r'''#!/bin/bash
# wie Star-CCM+: Kommandozeile ausgeben (mit Schluessel!), dann rechnen
echo "Starting STAR-CCM+ with: $0 $*"
echo "FSE_FALL=$FSE_FALL NP=$SLURM_NTASKS"
if [ -z "$FAKE_DIREKT" ]; then
  case " $* " in *" -batchsystem slurm "*) ;; *) echo "kein -batchsystem"; exit 3;; esac
else
  case " $* " in *" -batchsystem "*) echo "-batchsystem ohne Slurm"; exit 6;; esac
fi
[ -f basis_kopie.sim ] || { echo "basis_kopie.sim fehlt"; exit 4; }
[ -f geometrie.step ] || { echo "geometrie.step fehlt"; exit 5; }
sleep "${FAKE_STAR_DAUER:-1}"
mkdir -p Bilder/Velocity
echo bild > Bilder/Velocity/aoa_0.png
echo sim > fall.sim
if [ -f soll_scheitern ]; then
  printf 'status = fehler\ngrund = Netz kaputt (Attrappe)\n' > ERGEBNIS.txt
else
  printf 'status = ok\nabtrieb = 123.4\nwiderstand = 5.6\n' > ERGEBNIS.txt
fi
echo "[FSE] fertig"
'''


def ausfuehrbar(p: Path, text: str) -> Path:
    p.write_text(text.lstrip("\n"), encoding="utf-8", newline="\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return p


def kandidat(wurzel: Path, name: str, scheitern=False) -> Path:
    o = wurzel / "lauf_x" / name
    o.mkdir(parents=True)
    (o / "geometrie.step").write_text("STEP", encoding="utf-8")
    (o / "uebersicht.txt").write_text("x", encoding="utf-8")
    if scheitern:
        (o / "soll_scheitern").write_text("1", encoding="utf-8")
    return o


def main() -> int:
    if os.name == "nt" or shutil.which("bash") is None or shutil.which("setsid") is None:
        print("  [--] uebersprungen: braucht bash und setsid (Linux)")
        return 0
    print("HPC-Ausfuehrung (Attrappe statt echtem HPC)")
    tmp = Path(tempfile.mkdtemp(prefix="fse_hpc_"))
    try:
        home, binord = tmp / "home", tmp / "bin"
        home.mkdir(); binord.mkdir()
        ssh = ausfuehrbar(tmp / "ssh.py", FAKE_SSH)
        scp = ausfuehrbar(tmp / "scp.py", FAKE_SCP)
        ausfuehrbar(binord / "sbatch", FAKE_SBATCH)
        ausfuehrbar(binord / "squeue", FAKE_SQUEUE)
        ausfuehrbar(binord / "scancel", FAKE_SCANCEL)
        star = ausfuehrbar(home / "starccm+", FAKE_STAR)
        os.environ.update(FAKE_HPC_HOME=str(home), FAKE_HPC_BIN=str(binord))
        basis = tmp / "basis.sim"; basis.write_bytes(b"BASIS" * 1000)
        makro = tmp / "FseFall.java"; makro.write_text("// Makro", encoding="utf-8")
        lizenz = tmp / "lizenz_podkey.txt"; lizenz.write_text(SCHLUESSEL + " 3\n", encoding="utf-8")

        cfg = config.load(WURZEL / "config" / "default.yaml")
        cfg.data["starccm"].update(ausfuehrung="hpc", simdatei=str(basis), makro=str(makro),
                                   lizenz_datei=str(lizenz), gleichzeitig="auto",
                                   zusatz=[], zeitlimit_min=10, sim_speichern=False)
        cfg.data["hpc"].update(benutzer="", programm="")
        leer = starccm.aus_config(cfg)
        p = starccm.pruefe_einrichtung(leer)
        pruefe("ohne Benutzer und Programm meldet die Pruefung beides",
               any("benutzer" in x for x in p) and any("programm" in x for x in p), f"{len(p)} Meldungen")

        cfg.data["hpc"].update(benutzer="fse", programm=str(star), ssh=str(ssh), scp=str(scp),
                               abfrage_s=0.3, kerne=16, kerne_gesamt=48)
        einst = starccm.aus_config(cfg)
        pruefe("gleichzeitig auto = min(Lizenzplaetze 3, 48/16 = 3)", einst.gleichzeitig == 3,
               f"{einst.gleichzeitig}")
        pruefe("Einrichtung vollstaendig", starccm.pruefe_einrichtung(einst) == [],
               "; ".join(starccm.pruefe_einrichtung(einst)))

        # Jobskript
        js = hpc.jobskript(einst.hpc, name="K1", basis="fse_ml/_basis/a.sim",
                           makro="fse_ml/_makro/b.java", zeitlimit_min=120,
                           lizenzserver="1999@flex.cd-adapco.com", sim_speichern=False, zusatz=[])
        pruefe("Jobskript ohne Schluessel", SCHLUESSEL not in js)
        pruefe("Jobskript: --ntasks=16, --time=02:05:00, -batchsystem slurm, -mpi openmpi",
               all(t in js for t in ("--ntasks=16", "--time=02:05:00", "-batchsystem 'slurm'",
                                     "-mpi 'openmpi'")))
        f = tmp / "job_test.sh"; f.write_text(js, encoding="utf-8")
        r = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True)
        pruefe("Jobskript ist gueltiges bash", r.returncode == 0, r.stderr.strip()[:200])

        # 1. ganzer Ablauf
        o = kandidat(tmp, "G001_K01")
        t0 = time.time()
        ok, meldung = starccm.rechne_fall(o, einst, melden=lambda _t: None)
        pruefe("Kandidat auf dem HPC gerechnet", ok, meldung)
        pruefe("ERGEBNIS.txt lokal mit status ok", starccm.lies_status(o)[0] == "ok")
        log = (o / "star.log").read_text(encoding="utf-8") if (o / "star.log").exists() else ""
        pruefe("star.log zurueck, Schluessel geschwaerzt", "Starting STAR-CCM+" in log
               and SCHLUESSEL not in log and "***" in log)
        alle = [x for x in o.rglob("*") if x.is_file()]
        pruefe("kein Schluessel in irgendeiner lokalen Datei",
               not any(SCHLUESSEL in x.read_text(encoding="utf-8", errors="replace") for x in alle))
        pruefe("Bild zurueckgeholt", (o / "Bilder" / "Velocity" / "aoa_0.png").is_file())
        pruefe("keine .sim zurueck", not list(o.rglob("*.sim")), str(list(o.rglob("*.sim"))))
        pruefe("keine .podkey, kein FERTIG_HPC lokal",
               not (o / ".podkey").exists() and not (o / "FERTIG_HPC").exists())
        pruefe("hpc.log und hpc_slurm.log da", (o / "hpc.log").is_file() and (o / "hpc_slurm.log").is_file())
        laeufe = home / "fse_ml" / "laeufe"
        pruefe("Ordner auf dem HPC geloescht", not any(laeufe.iterdir()), str(list(laeufe.iterdir())))
        pruefe("Basis-Sim liegt einmal auf dem HPC", len(list((home / "fse_ml" / "_basis").iterdir())) == 1)
        pruefe("kein Zwischenordner .hpc_* lokal", not list(o.parent.glob(".hpc_*")))
        print(f"       (Dauer {time.time() - t0:.1f} s)")

        # 2. noch einmal: Basis-Sim wird nicht neu hochgeladen
        o2 = kandidat(tmp, "G001_K02")
        vorher = (home / "fse_ml" / "_basis").stat().st_mtime_ns
        ok, meldung = starccm.rechne_fall(o2, einst)
        nachher = list((home / "fse_ml" / "_basis").iterdir())
        pruefe("zweiter Kandidat ok, Basis-Sim nicht doppelt", ok and len(nachher) == 1, meldung)

        # 3. sim_speichern
        o3 = kandidat(tmp, "G001_K03")
        ok, meldung = starccm.rechne_fall(o3, replace(einst, sim_speichern=True))
        pruefe("mit sim_speichern kommt fall.sim zurueck", ok and (o3 / "fall.sim").is_file(), meldung)

        # 3b. Variante nachrechnen mit .sim (22.11.2026): Eingaben liegen nach dem
        # Aufraeumen in Daten/, das Ergebnis kommt mit fall.sim zurueck
        from fse_aero import nachrechnen
        var = tmp / "Projekt" / "19-11-2026_21-58-43_Optimization" / "02_Prozessdateien" / \
            "01_Varianten" / "OPT_G003_CHILD_0001"
        (var / "Daten").mkdir(parents=True)
        (var / "Daten" / "geometrie.step").write_text("STEP", encoding="utf-8")
        (var / "Daten" / "gen_03_kandidat_01.txt").write_text("anzahl_elemente = 3\n", encoding="utf-8")
        (var / "Daten" / "verlauf_cl.csv").write_text("i,cl\n", encoding="utf-8")
        (var / "ERGEBNIS.txt").write_text("status = ok\n", encoding="utf-8")
        neu = nachrechnen.vorbereiten(var, tmp / "Nachrechnen")
        pruefe("Nachrechnen: neuer Ordner mit Projektnamen, nur die Eingaben (STEP, Uebersicht)",
               neu.name.startswith("Projekt_OPT_G003_CHILD_0001_")
               and (neu / "geometrie.step").exists() and (neu / "gen_03_kandidat_01.txt").exists()
               and not (neu / "verlauf_cl.csv").exists() and not (neu / "ERGEBNIS.txt").exists(),
               ", ".join(sorted(x.name for x in neu.iterdir())))
        cfg.data["starccm"]["sim_speichern"] = False
        ok, meldung = nachrechnen.rechnen(neu, cfg, melden=lambda _t: None)
        pruefe("Nachrechnen: gerechnet, fall.sim liegt im Ordner (auch vom HPC)",
               ok and (neu / "fall.sim").exists(), meldung)
        try:
            nachrechnen.vorbereiten(tmp / "gibtsnicht")
            pruefe("Nachrechnen ohne STEP meldet einen lesbaren Fehler", False)
        except FileNotFoundError as fehler:
            pruefe("Nachrechnen ohne STEP meldet einen lesbaren Fehler", "geometrie.step" in str(fehler))

        # 4. Star meldet Fehler
        o4 = kandidat(tmp, "G001_K04", scheitern=True)
        ok, meldung = starccm.rechne_fall(o4, einst)
        pruefe("Fehler von Star kommt als Grund an", not ok and "Netz kaputt" in meldung, meldung)

        # 5. Anhalten waehrend der Rechnung
        os.environ["FAKE_STAR_DAUER"] = "30"
        o5 = kandidat(tmp, "G001_K05")
        start = time.time()
        ok, meldung = starccm.rechne_fall(o5, einst, abbrechen=lambda: time.time() - start > 3)
        pruefe("Anhalten: Rueckmeldung angehalten, keine ERGEBNIS.txt",
               not ok and meldung == starccm.ANGEHALTEN and not (o5 / "ERGEBNIS.txt").exists(), meldung)
        time.sleep(0.5)
        pruefe("Anhalten: Job beendet, Ordner auf dem HPC geloescht",
               not any(laeufe.iterdir()) and time.time() - start < 20)
        os.environ["FAKE_STAR_DAUER"] = "2"

        # 6. drei gleichzeitig (wie Phis Framework mit max_parallel 3)
        os_ = [kandidat(tmp, f"G002_K0{i}") for i in range(1, 4)]
        antworten = {}

        def eins(o):
            antworten[o.name] = starccm.rechne_fall(o, einst)
        t0 = time.time()
        faeden = [threading.Thread(target=eins, args=(o,)) for o in os_]
        for t in faeden:
            t.start()
        for t in faeden:
            t.join(120)
        dauer = time.time() - t0
        pruefe("drei gleichzeitig: alle ok", all(a[0] for a in antworten.values()) and len(antworten) == 3,
               str({k: v[1] for k, v in antworten.items()}))
        pruefe("drei gleichzeitig: parallel, nicht nacheinander", dauer < 3 * 2 + 4, f"{dauer:.1f} s")

        # 7. HPC nicht erreichbar
        os.environ["FAKE_SSH_FAIL"] = "1"
        o7 = kandidat(tmp, "G003_K01")
        ok, meldung = starccm.rechne_fall(o7, einst)
        del os.environ["FAKE_SSH_FAIL"]
        pruefe("HPC nicht erreichbar: Fehler mit Grund, ERGEBNIS.txt status fehler",
               not ok and "HPC" in meldung and starccm.lies_status(o7)[0] == "fehler", meldung[:120])

        # 7b. ohne Slurm (23.11.2026: Slurm aus) - sbatch/squeue/scancel gibt es nicht
        for prog in ("sbatch", "squeue", "scancel"):
            (binord / prog).rename(binord / (prog + "_aus"))
        os.environ["FAKE_DIREKT"] = "1"
        direkt = replace(einst, hpc=replace(einst.hpc, start="direkt"))
        # mehr Kerne je Rechnung, als der Rechner hat: klare Meldung statt endlos warten
        try:
            hpc._platz_abwarten(replace(direkt.hpc, kerne=100000), lambda _t: None, lambda: False, "K")
            zu_klein = ""
        except hpc.VerbindungsFehler as f:
            zu_klein = str(f)
        pruefe("ohne Slurm: zu viele Kerne je Rechnung -> Meldung statt Warten",
               "hat nur" in zu_klein and "weniger Kerne" in zu_klein, zu_klein[:120])
        # zwei Starts kurz nacheinander: der zweite zaehlt den ersten mit, obwohl die Last ihn noch nicht zeigt
        n_cpu = os.cpu_count() or 2
        halb = replace(direkt.hpc, kerne=int(0.95 * n_cpu / 2) + 1, abfrage_s=0.2)
        hpc._FRISCH.clear()
        erster = hpc._platz_abwarten(halb, lambda _t: None, lambda: False, "K")
        t_w = time.time()
        zweiter = hpc._platz_abwarten(halb, lambda _t: None, lambda: time.time() - t_w > 1.5, "K")
        pruefe("ohne Slurm: zweiter Start wartet, bis der erste in der Last auftaucht",
               erster is True and zweiter is False, f"{n_cpu} Kerne, je {halb.kerne}")
        hpc._FRISCH.clear()
        direkt = replace(direkt, hpc=replace(direkt.hpc, kerne=1))
        js_d = hpc.jobskript(direkt.hpc, name="K1", basis="fse_ml/_basis/a.sim",
                             makro="fse_ml/_makro/b.java", zeitlimit_min=120,
                             lizenzserver="1999@flex.cd-adapco.com", sim_speichern=False, zusatz=[])
        pruefe("ohne Slurm: Jobskript mit timeout 125m, ohne -batchsystem, Kerne aus Einstellung",
               "timeout --signal=TERM --kill-after=120 125m" in js_d and "-batchsystem" not in js_d
               and 'NP="${SLURM_NTASKS:-1}"' in js_d)
        od = kandidat(tmp, "G004_K01")
        ok, meldung = starccm.rechne_fall(od, direkt)
        pruefe("ohne Slurm: Kandidat gerechnet, Ergebnis zurueck, HPC-Ordner geloescht",
               ok and starccm.lies_status(od)[0] == "ok" and not any(laeufe.iterdir()), meldung)
        log_d = (od / "star.log").read_text(encoding="utf-8") if (od / "star.log").exists() else ""
        pruefe("ohne Slurm: Schluessel geschwaerzt", SCHLUESSEL not in log_d and "***" in log_d)
        # mit Rechenknoten: Start, Stand und Last laufen ueber ssh node01
        ausfuehrbar(binord / "ssh", FAKE_KNOTEN_SSH)
        (home / ".knoten_log").unlink(missing_ok=True)
        hpc._FRISCH.clear()
        mit_knoten = replace(direkt, hpc=replace(direkt.hpc, knoten="node01"))
        ok_k = kandidat(tmp, "G004_K03")
        ok, meldung = starccm.rechne_fall(ok_k, mit_knoten)
        k_log = (home / ".knoten_log").read_text(encoding="utf-8").split() \
            if (home / ".knoten_log").exists() else []
        pruefe("ohne Slurm mit Knoten: gerechnet, Start/Stand/Last ueber ssh node01",
               ok and starccm.lies_status(ok_k)[0] == "ok" and len(k_log) >= 3
               and set(k_log) == {"node01"}, f"{meldung}; {len(k_log)} Aufrufe")
        os.environ["FAKE_KNOTEN_FAIL"] = "1"
        try:
            hpc._stand(mit_knoten.hpc, "12345", "gibtsnicht")
            stumm = "keine Ausnahme"
        except hpc.VerbindungsFehler as f:
            stumm = str(f)
        del os.environ["FAKE_KNOTEN_FAIL"]
        pruefe("ohne Slurm: Knoten antwortet nicht -> Verbindungsfehler, nicht 'fertig'",
               "antwortet nicht" in stumm, stumm[:120])
        (binord / "ssh").rename(binord / "ssh_knoten_aus")
        os.environ["FAKE_STAR_DAUER"] = "30"
        hpc._FRISCH.clear()
        oa = kandidat(tmp, "G004_K02")
        start = time.time()
        ok, meldung = starccm.rechne_fall(oa, direkt, abbrechen=lambda: time.time() - start > 3)
        time.sleep(1.0)
        rest = subprocess.run(["pgrep", "-f", str(home / "starccm+")], capture_output=True, text=True)
        pruefe("ohne Slurm: Anhalten beendet den Prozess und raeumt auf",
               not ok and meldung == starccm.ANGEHALTEN and not rest.stdout.strip()
               and not any(laeufe.iterdir()), meldung)
        os.environ["FAKE_STAR_DAUER"] = "2"
        del os.environ["FAKE_DIREKT"]
        for prog in ("sbatch", "squeue", "scancel"):
            (binord / (prog + "_aus")).rename(binord / prog)

        # 7c. HPC_einrichten ohne Slurm: Knoten-Auswahl (ssh nachgestellt)
        sys.path.insert(0, str(WURZEL / "tools"))
        import hpc_einrichten as he

        gefragt = []

        def falsches_ssh(_h, befehl, zeit_s=60, eingabe=None):
            gefragt.append(befehl)
            if befehl.startswith("hostname"):
                return "masternode\n8\n0.5\n"
            if "/etc/hosts" in befehl:
                return "localhost\nmasternode\nnode01\nnode02\nipv6-allnodes\nip6-allrouters\n"
            if "node02" in befehl and "nproc" in befehl:
                raise hpc.VerbindungsFehler("Permission denied (publickey)")
            if "node01" in befehl and "nproc" in befehl:
                return "96\n3.0\nHOME_OK\nSTAR_OK\n"
            return "JA\n"
        gesetzt = {}
        alt = (hpc.ssh_ok, he.frage, he.setze)
        hpc.ssh_ok = falsches_ssh
        he.frage = lambda _t, vorgabe="": vorgabe
        he.setze = lambda _d, abschnitt, k, w: gesetzt.__setitem__(f"{abschnitt}.{k}", w)
        try:
            n_k = he.knoten_waehlen(tmp / "egal.yaml", replace(einst.hpc, programm="/opt/star"))
        finally:
            hpc.ssh_ok, he.frage, he.setze = alt
        pruefe("HPC_einrichten ohne Slurm: schlaegt erreichbaren Knoten mit gleichem Home vor",
               gesetzt.get("hpc.knoten", "").strip('"') == "node01" and n_k == 96, f"{gesetzt}, {n_k}")
        pruefe("HPC_einrichten ohne Slurm: ipv6-allnodes/ip6-allrouters zaehlen nicht als Rechner",
               not any(re.search(r"allnodes|allrouters", x) for x in gefragt),
               [x for x in gefragt if "all" in x])

        # 8. lokal bleibt lokal
        lokal = replace(einst, ausfuehrung="lokal", hpc=None)
        pruefe("ausfuehrung lokal prueft wieder das lokale Programm",
               any("Star-CCM+ nicht gefunden" in x for x in starccm.pruefe_einrichtung(
                   replace(lokal, programm=str(tmp / "gibtsnicht")))))
    finally:
        subprocess.run(["pkill", "-f", str(tmp)], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)

    n_ok = sum(ergebnisse)
    print(f"\n{n_ok}/{len(ergebnisse)} Pruefungen bestanden")
    return 0 if n_ok == len(ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(main())
