"""HPC einrichten und pruefen - einmal je Rechner (seit 20.11.2026).

Aufruf (am besten ueber HPC_einrichten.bat im Ordner 04_Testlauf_ML):

    python tools/hpc_einrichten.py [--config config/default.yaml] [--testfall ORDNER]

Was passiert, Schritt fuer Schritt:
  1. Der Abschnitt hpc: kommt in die Konfiguration, falls er fehlt.
  2. Benutzername auf dem HPC (wird einmal gefragt).
  3. SSH-Schluessel: wird auf diesem Rechner angelegt, falls keiner da ist,
     und einmal auf den HPC kopiert. NUR dabei fragt ssh selbst nach dem
     HPC-Passwort - du tippst es direkt in ssh, das Werkzeug sieht und
     speichert es nicht. Danach geht die Anmeldung ohne Passwort.
  4. Auf dem HPC: Laeuft Slurm? Wie viel Platz ist frei? Wo liegt Star-CCM+?
     Der Pfad wird eingetragen.
  5. Auf Wunsch: einen Testfall auf dem HPC rechnen.
  6. Auf Wunsch: ab jetzt immer auf dem HPC rechnen (starccm: ausfuehrung: hpc).

Der Lizenzschluessel wird hier nie angezeigt.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import config, dd_lauf, hpc, starccm  # noqa: E402

HPC_BLOCK = """
hpc:
  # Nur fuer starccm: ausfuehrung: hpc (siehe fse_aero/hpc.py). Anmeldung nur per
  # SSH-Schluessel - nie ein Passwort hier eintragen. Eingerichtet mit
  # tools/hpc_einrichten.py.
  rechner: 192.168.5.15
  benutzer: ""
  programm: ""
  ordner: fse_ml
  kerne: 32
  kerne_gesamt: 160
  partition: ""
  mpi: openmpi
  batchsystem: slurm
  zusatz: []
  abfrage_s: 20
"""

# Sucht starccm+ in den ueblichen Ordnern (bis 7 Ebenen tief) - Phi hat 2606 am
# 20.11.2026 "nicht ganz sauber" unter /opt/ohpc/pub/apps/siemens installiert.
STAR_SUCHE = ("for o in /opt/ohpc/pub /opt/Siemens /opt/siemens $HOME; do "
              "[ -d \"$o\" ] && find \"$o\" -maxdepth 7 -path '*star/bin/starccm+' "
              "\\( -type f -o -type l \\) 2>/dev/null; done; command -v starccm+ 2>/dev/null")


def titel(t):
    print("\n" + "=" * 70 + f"\n {t}\n" + "=" * 70)


def gut(t):
    print(f"  [ok] {t}")


def schlecht(t):
    print(f"  [!!] {t}")


def frage(t, vorgabe=""):
    try:
        a = input(f"  {t}" + (f" [{vorgabe}]" if vorgabe else "") + ": ").strip()
    except EOFError:
        a = ""
    return a or vorgabe


def ja(t):
    return frage(t + " (j/n)", "n").lower().startswith("j")


# ----------------------------------------------------------------------
# Konfigurationsdatei zeilenweise aendern (Kommentare bleiben stehen)
# ----------------------------------------------------------------------

def setze(datei: Path, abschnitt: str, schluessel: str, wert: str) -> None:
    zeilen = datei.read_text(encoding="utf-8").splitlines(keepends=True)
    drin, ende, gesetzt = False, None, False
    for i, z in enumerate(zeilen):
        if re.match(r"^\S", z) and not z.lstrip().startswith("#"):
            if drin and ende is None:
                ende = i
            drin = z.startswith(abschnitt + ":")
            continue
        if drin:
            m = re.match(r"^(\s+" + re.escape(schluessel) + r":\s*)([^#\r\n]*?)(\s+#[^\r\n]*)?(\r?\n)?$", z)
            if m:
                zeilen[i] = m.group(1) + wert + (m.group(3) or "") + (m.group(4) or "\n")
                gesetzt = True
    if not gesetzt:
        if not any(z.startswith(abschnitt + ":") for z in zeilen):
            raise ValueError(f"Abschnitt {abschnitt}: fehlt in {datei}")
        if drin and ende is None:
            ende = len(zeilen)
        while ende > 0 and not zeilen[ende - 1].strip():
            ende -= 1
        if ende > 0 and not zeilen[ende - 1].endswith("\n"):
            zeilen[ende - 1] += "\n"
        zeilen.insert(ende, f"  {schluessel}: {wert}\n")
    datei.write_text("".join(zeilen), encoding="utf-8")


def text(wert: str) -> str:
    return '"' + str(wert).replace("\\", "/").replace('"', "") + '"'


def abschnitt_sicherstellen(datei: Path) -> None:
    s = datei.read_text(encoding="utf-8")
    if not re.search(r"^hpc:", s, re.M):
        datei.write_text(s.rstrip("\n") + "\n" + HPC_BLOCK, encoding="utf-8")
        gut("Abschnitt hpc: in die Konfiguration eingetragen")
    if not re.search(r"^\s+ausfuehrung:", s, re.M):
        setze(datei, "starccm", "ausfuehrung", "lokal")


# ----------------------------------------------------------------------

def ssh_schluessel(h: hpc.HpcEinstellungen) -> Path | None:
    """Privaten Schluessel finden oder anlegen."""
    if h.schluessel:
        return Path(h.schluessel)
    ordner = Path.home() / ".ssh"
    for name in ("id_ed25519", "id_rsa", "id_ecdsa"):
        if (ordner / name).is_file():
            gut(f"SSH-Schluessel vorhanden: {ordner / name}")
            return ordner / name
    keygen = hpc.programm("ssh-keygen")
    if keygen is None:
        schlecht("ssh-keygen nicht gefunden - OpenSSH-Client installieren "
                 "(Einstellungen > Apps > Optionale Features).")
        return None
    ordner.mkdir(exist_ok=True)
    ziel = ordner / "id_ed25519"
    r = subprocess.run([keygen, "-t", "ed25519", "-N", "", "-C", "fse-aero", "-f", str(ziel)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        schlecht(f"Schluessel liess sich nicht anlegen: {r.stderr.strip()}")
        return None
    gut(f"SSH-Schluessel angelegt: {ziel}")
    return ziel


def anmeldung_ok(h) -> bool:
    try:
        r = hpc.ssh(h, "echo FSE_OK", zeit_s=40)
    except hpc.VerbindungsFehler as f:
        print(f"       {f}")
        return False
    return "FSE_OK" in (r.stdout or "")


def schluessel_kopieren(h, schluessel: Path) -> None:
    pub = Path(str(schluessel) + ".pub").read_text(encoding="utf-8").strip()
    print("\n  Jetzt fragt ssh EINMAL nach deinem HPC-Passwort.")
    print("  Beim Tippen siehst du nichts - das ist normal. Danach Enter.")
    print("  (Das Passwort geht direkt an ssh. Das Werkzeug sieht es nicht und speichert es nicht.)\n")
    befehl = ("mkdir -p ~/.ssh && chmod 700 ~/.ssh && touch ~/.ssh/authorized_keys && "
              "chmod 600 ~/.ssh/authorized_keys && "
              f"(grep -qxF '{pub}' ~/.ssh/authorized_keys || echo '{pub}' >> ~/.ssh/authorized_keys) "
              "&& echo SCHLUESSEL_EINGETRAGEN")
    aufruf = hpc._start_programm(h, "ssh") + ["-o", "StrictHostKeyChecking=accept-new",
                                              "-o", "ConnectTimeout=20", h.ziel, befehl]
    subprocess.run(aufruf)


def star_finden(h) -> list[str]:
    try:
        aus = hpc.ssh_ok(h, STAR_SUCHE + "; true", zeit_s=240)
    except hpc.VerbindungsFehler:
        return []
    return sorted({z.strip() for z in aus.splitlines() if z.strip().endswith("starccm+")})


def version(pfad: str) -> tuple:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", pfad)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def testfall(cfg_datei: Path, quelle: Path, kerne_liste: list[int] | None = None) -> None:
    """Einen Kandidatenordner auf dem HPC rechnen - bei mehreren Kernzahlen
    nacheinander je einmal, damit man sieht, ab wann mehr Kerne nichts mehr bringen."""
    zeiten = []
    for k in (kerne_liste or [None]):
        dauer = _ein_testfall(cfg_datei, quelle, k)
        if dauer is None:
            return
        zeiten.append((k, dauer))
    if len(zeiten) > 1:
        print("\n  Vergleich der Kernzahlen (gleicher Fall):")
        basis = zeiten[0][1]
        for k, d in zeiten:
            print(f"     {k:4d} Kerne: {d:5.1f} min   (x{basis / d:.2f} gegenueber {zeiten[0][0]} Kernen)")
        print("  Faustregel: bringt die Verdopplung weniger als x1,4, lohnt sie sich nicht - dann lieber\n"
              "  mehr Rechnungen gleichzeitig mit weniger Kernen.")


def _ein_testfall(cfg_datei: Path, quelle: Path, kerne: int | None) -> float | None:
    if not (quelle / "geometrie.step").is_file():
        schlecht(f"In {quelle} liegt keine geometrie.step - das ist kein Kandidatenordner.")
        return
    cfg = config.load(cfg_datei)
    einst = starccm.aus_config(cfg)
    h = hpc.aus_config(cfg)
    if kerne:
        h = replace(h, kerne=int(kerne))
    einst = replace(einst, ausfuehrung="hpc", hpc=h, gleichzeitig=1)
    probleme = starccm.pruefe_einrichtung(einst)
    if probleme:
        for p in probleme:
            schlecht(p)
        return None
    ziel_wurzel = Path.home() / "FSE_Testlauf" / "HPC_Test"
    ziel = ziel_wurzel / f"{datetime.now():%Y%m%d_%H%M%S}_{quelle.name}_{einst.hpc.kerne}k"
    shutil.copytree(quelle, ziel, ignore=shutil.ignore_patterns(
        "ERGEBNIS.txt", "star.log", "*.sim", "Bilder", "Daten", "Protokolle", "*.png", "*.csv",
        "FERTIG*", "hpc*"))
    print(f"\n  Testfall: {ziel}")
    print(f"  {einst.hpc.kerne} Kerne, Basis-Sim {Path(einst.simdatei).name}. "
          "Das dauert (2D: etwa 5-30 min). Abbrechen: Strg+C.\n")
    t0 = time.time()
    try:
        ok, meldung = starccm.rechne_fall(ziel, einst, melden=lambda t: print("   ", t))
    except KeyboardInterrupt:
        print("\n  Abgebrochen. Laeuft der Job noch, auf dem HPC mit squeue / scancel nachsehen.")
        return None
    dauer = (time.time() - t0) / 60
    print()
    (gut if ok else schlecht)(f"Testfall mit {einst.hpc.kerne} Kernen: {meldung} ({dauer:.1f} min)")
    erg = ziel / "ERGEBNIS.txt"
    if erg.exists():
        print("\n" + "\n".join("     " + z for z in erg.read_text(encoding="utf-8",
                                                                errors="replace").splitlines()[:25]))
    bilder = list(ziel.rglob("*.png"))
    (gut if bilder else schlecht)(f"{len(bilder)} Bilder zurueckgekommen" + (
        "" if bilder else " - dann in config/default.yaml unter hpc: zusatz: [\"-mesa\"] eintragen "
                          "und den Test wiederholen"))
    print(f"\n  Alles liegt in {ziel}")
    return dauer if ok else None


def knoten_waehlen(datei: Path, h: hpc.HpcEinstellungen) -> int:
    """Ohne Slurm: auf welchem Rechner soll Star-CCM+ laufen? Sucht Rechenknoten
    in /etc/hosts, prueft Anmeldung ohne Passwort, gleiches Home und Star-CCM+.
    Gibt die Kerne des gewaehlten Rechners zurueck (0 = unbekannt)."""
    titel("3b. Wo rechnen (ohne Slurm)?")
    h = replace(h, start="direkt", knoten="")
    print("  Ohne Slurm startet das Werkzeug Star-CCM+ selbst. Am besten auf einem Rechenknoten;\n"
          "  geht das nicht, direkt auf dem Anmelderechner.")
    zeilen = []                       # (name, kerne, last, home_ok, star_ok)
    try:
        aus = hpc.ssh_ok(h, "hostname; nproc; cut -d' ' -f1 /proc/loadavg", zeit_s=60).split()
        zeilen.append(("", int(aus[1]), float(aus[2]), True,
                       not h.programm or hpc.ssh_ok(h, f"test -x '{h.programm}' && echo JA || echo NEIN",
                                                    zeit_s=60).strip().endswith("JA")))
        anmelde = aus[0]
    except (hpc.VerbindungsFehler, ValueError, IndexError):
        anmelde = h.rechner
    try:
        namen = hpc.ssh_ok(h, "awk '!/^#/ && NF>=2 {for(i=2;i<=NF;i++) print $i}' /etc/hosts | sort -u",
                           zeit_s=60).split()
    except hpc.VerbindungsFehler:
        namen = []
    namen = [n for n in namen if re.search(r"node|^cn\d|compute|knoten", n, re.I)
             and "master" not in n.lower() and n != anmelde
             and not re.search(r"^ip6-|^ipv6-|allnodes|allrouters|localhost", n, re.I)][:8]
    marke = f".fse_knoten_test_{os.getpid()}"
    try:
        hpc.ssh_ok(h, f"touch ~/{marke}", zeit_s=60)
    except hpc.VerbindungsFehler:
        pass
    for n in namen:
        befehl = (f"nproc; cut -d' ' -f1 /proc/loadavg; test -f ~/{marke} && echo HOME_OK; "
                  + (f"test -x '{h.programm}' && echo STAR_OK" if h.programm else "echo STAR_OK"))
        try:
            aus = hpc.ssh_ok(h, hpc.auf_knoten(replace(h, knoten=n), befehl), zeit_s=90).split()
            zeilen.append((n, int(aus[0]), float(aus[1]), "HOME_OK" in aus, "STAR_OK" in aus))
        except (hpc.VerbindungsFehler, ValueError, IndexError):
            zeilen.append((n, 0, 0.0, False, False))
    try:
        hpc.ssh_ok(h, f"rm -f ~/{marke}", zeit_s=60)
    except hpc.VerbindungsFehler:
        pass
    print()
    for name, kerne, last, home_ok, star_ok in zeilen:
        if not kerne:
            print(f"       {name:<14} nicht erreichbar (ohne Passwort)")
            continue
        print(f"       {name or anmelde + ' (Anmelderechner)':<14} {kerne:>3} Kerne, Last {last:5.1f}, "
              f"Home {'gleich' if home_ok else 'ANDERS'}, Star-CCM+ {'da' if star_ok else 'FEHLT'}")
    brauchbar = [z for z in zeilen if z[0] and z[1] and z[3] and z[4]]
    vorschlag = max(brauchbar, key=lambda z: z[1] - z[2])[0] if brauchbar else ""
    if not namen:
        print("       (keine Rechenknoten in /etc/hosts gefunden)")
    wahl = frage("Auf welchem Rechner rechnen? Namen eintippen, '-' = Anmelderechner",
                 vorschlag or "-").strip()
    wahl = "" if wahl in ("-", anmelde) else wahl
    setze(datei, "hpc", "knoten", text(wahl))
    gut(f"knoten = {wahl or '(leer) - Anmelderechner ' + anmelde}")
    gewaehlt = next((z for z in zeilen if z[0] == wahl), None)
    if gewaehlt and wahl and not (gewaehlt[3] and gewaehlt[4]):
        schlecht("Auf diesem Knoten fehlt das gleiche Home oder Star-CCM+ - die Rechnung wird scheitern.")
    return gewaehlt[1] if gewaehlt else 0


def main() -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("--config", default=str(WURZEL / "config" / "default.yaml"))
    z.add_argument("--testfall", default="")
    a = z.parse_args()
    datei = Path(a.config)

    titel("1. Konfiguration")
    print(f"  {datei}")
    abschnitt_sicherstellen(datei)
    cfg = config.load(datei)
    h = hpc.aus_config(cfg)

    titel("2. Anmeldung am HPC")
    print("  Der HPC ist nur im Uni-Netz erreichbar (Uni-PC oder Cisco-VPN).")
    rechner = frage("Adresse des HPC", h.rechner)
    benutzer = frage("Dein Benutzername auf dem HPC", h.benutzer)
    if not benutzer:
        schlecht("Ohne Benutzername geht es nicht.")
        return 1
    setze(datei, "hpc", "rechner", rechner)
    setze(datei, "hpc", "benutzer", text(benutzer))
    h = replace(h, rechner=rechner, benutzer=benutzer)
    for welches in ("ssh", "scp"):
        if hpc.programm(getattr(h, welches)) is None:
            schlecht(f"{welches} nicht gefunden. Windows: Einstellungen > Apps > Optionale "
                     "Features > OpenSSH-Client hinzufuegen, dann neu starten.")
            return 1
    gut("ssh und scp vorhanden")
    schluessel = ssh_schluessel(h)
    if schluessel is None:
        return 1
    if anmeldung_ok(h):
        gut(f"Anmeldung als {h.ziel} ohne Passwort klappt")
    else:
        print("  Anmeldung ohne Passwort geht noch nicht - der Schluessel muss einmal auf den HPC.")
        schluessel_kopieren(h, schluessel)
        if not anmeldung_ok(h):
            schlecht("Anmeldung ohne Passwort klappt immer noch nicht. Pruefen: Uni-Netz/VPN da? "
                     "Benutzername richtig? Passwort richtig eingegeben?")
            return 1
        gut("Anmeldung ohne Passwort klappt jetzt")

    titel("3. Der HPC")
    direkt = str(cfg.get("hpc.start", "slurm")) == "direkt"
    kerne_rechner = 0
    try:
        sinfo = hpc.ssh_ok(h, "sinfo -h -o '%P %a %D %c %t' 2>&1", zeit_s=60).strip()
    except hpc.VerbindungsFehler as f:
        sinfo = str(f)
    if "Unable to contact" in sinfo or not sinfo:
        schlecht(f"Slurm antwortet nicht: {sinfo or 'keine Ausgabe'}")
        print("  Slurm kann nur jemand mit Admin-Rechten wieder starten (Dienst slurmctld).\n"
              "  Bis dahin kann das Werkzeug OHNE Slurm rechnen: Es startet Star-CCM+ per ssh\n"
              "  direkt auf dem HPC und wartet vorher, bis genug Kerne frei sind.\n"
              "  Bitte vorher Phi/Bryan Bescheid geben - ohne Slurm verteilt niemand die Kerne.")
        if ja("Ohne Slurm direkt auf dem HPC rechnen?"):
            setze(datei, "hpc", "start", "direkt")
            gut("start = direkt (ohne Slurm)")
            direkt = True
        try:
            last = hpc.ssh_ok(h, "nproc; cut -d' ' -f1-3 /proc/loadavg", zeit_s=60).split()
            gut(f"HPC: {last[0]} Kerne, Last gerade {' / '.join(last[1:4])} (1/5/15 min)")
        except (hpc.VerbindungsFehler, IndexError):
            pass
    else:
        gut("Slurm laeuft:")
        print("\n".join("       " + z for z in sinfo.splitlines()[:8]))
        if direkt and ja("Wieder ueber Slurm rechnen?"):
            setze(datei, "hpc", "start", "slurm")
            gut("start = slurm")
            direkt = False
    try:
        platz = hpc.ssh_ok(h, "df -h ~ | tail -1", zeit_s=60).split()
        if len(platz) >= 5:
            gut(f"Platz im Home: {platz[3]} frei von {platz[1]} ({platz[4]} belegt)")
    except hpc.VerbindungsFehler:
        pass
    gefunden = star_finden(h)
    lokal = version(str(cfg.get("starccm.programm", "")))
    if gefunden:
        gefunden.sort(key=lambda p: (version(p)[:2] == lokal[:2], version(p)))
        wahl = gefunden[-1]
        print("  Star-CCM+ auf dem HPC:")
        for p in gefunden:
            print(f"       {'->' if p == wahl else '  '} {p}")
        if h.programm and h.programm in gefunden:
            wahl = h.programm
        wahl = frage("Welches nehmen? (Enter = markiertes)", wahl)
        setze(datei, "hpc", "programm", text(wahl))
        gut(f"eingetragen: {wahl}")
        if lokal[:2] != (0, 0) and version(wahl)[:2] != lokal[:2]:
            schlecht(f"Achtung: lokal ist Version {'.'.join(map(str, lokal))}, auf dem HPC "
                     f"{'.'.join(map(str, version(wahl)))}. Eine aeltere Version oeffnet die Basis-Sim nicht.")
    else:
        schlecht("Star-CCM+ nicht automatisch gefunden.")
        print("  Den Pfad findest du so: in einem zweiten CMD-Fenster  ssh BENUTZER@192.168.5.15  und dort\n"
              "     find /opt -name starccm+ -path '*star/bin*' 2>/dev/null\n"
              "  Die Zeile mit 21.04 kopieren und hier einfuegen (Rechtsklick).")
        von_hand = frage("Pfad zu star/bin/starccm+ (Enter = ueberspringen)", h.programm).strip().strip('"')
        if von_hand:
            try:
                da = hpc.ssh_ok(h, f"test -x '{von_hand}' && echo JA || echo NEIN", zeit_s=60).strip()
            except hpc.VerbindungsFehler:
                da = ""
            if da.endswith("JA"):
                setze(datei, "hpc", "programm", text(von_hand))
                gut(f"eingetragen: {von_hand}")
            else:
                schlecht(f"Auf dem HPC gibt es kein ausfuehrbares {von_hand} - nichts eingetragen.")

    if direkt:
        h = hpc.aus_config(config.load(datei))
        kerne_rechner = knoten_waehlen(datei, h)

    titel("4. Lizenz")
    lizenz = str(cfg.get("starccm.lizenz_datei", "") or "")
    if not lizenz and dd_lauf.lizenz_datei().is_file():
        lizenz = str(dd_lauf.lizenz_datei())
        setze(datei, "starccm", "lizenz_datei", text(lizenz))
    try:
        plaetze = sum(n for _s, n in starccm.lies_lizenzdatei(lizenz)) if lizenz else 0
    except starccm.LizenzFehler:
        plaetze = 0
    if plaetze:
        gut(f"Lizenzdatei {lizenz}: {plaetze} Platz/Plaetze (Schluessel wird nicht angezeigt)")
    else:
        schlecht("Keine Lizenzdatei - einmal einen Fall lokal rechnen (Schritt 2), dann fragt "
                 "das schwarze Fenster nach dem Schluessel.")

    titel("5. Kerne")
    print("  Die Lizenz (Power-on-Demand, -power) begrenzt nur, wie viele Rechnungen GLEICHZEITIG")
    print("  laufen, nicht die Kerne je Rechnung. Der HPC hat 2 Knoten mit je 96 Kernen.")
    print("  Fuer 2D bringen viele Kerne je Rechnung irgendwann nichts mehr - der Testfall unten")
    print("  kann das mit zwei Kernzahlen nachmessen.")
    vorgabe_gesamt = str(cfg.get("hpc.kerne_gesamt", 160) or 160)
    if direkt:
        print("  Ohne Slurm laeuft alles auf EINEM Rechner"
              + (f" mit {kerne_rechner} Kernen" if kerne_rechner else "")
              + ". Insgesamt lieber hoechstens 2/3 davon,\n  damit Prof. Karl & Co. noch Platz haben."
              " Das Werkzeug wartet ausserdem, bis genug Kerne frei sind.")
        if kerne_rechner:
            vorgabe_gesamt = str(min(int(vorgabe_gesamt), max(16, kerne_rechner * 2 // 3 // 16 * 16)))
    kerne = frage("Kerne je Rechnung", str(cfg.get("hpc.kerne", 32) or 32))
    gesamt = frage("Kerne fuer alle Rechnungen zusammen (Rest bleibt fuer die anderen)",
                   vorgabe_gesamt)
    try:
        setze(datei, "hpc", "kerne", str(int(kerne)))
        setze(datei, "hpc", "kerne_gesamt", str(int(gesamt)))
        gut(f"{int(kerne)} Kerne je Rechnung, hoechstens {int(gesamt) // int(kerne)} gleichzeitig "
            f"(und nie mehr als Lizenzplaetze)")
    except ValueError:
        schlecht("Keine Zahl - Werte bleiben, wie sie waren.")

    cfg = config.load(datei)
    titel("6. Testfall auf dem HPC")
    quelle = a.testfall
    if not quelle and ja("Jetzt einen Testfall auf dem HPC rechnen?"):
        quelle = frage("Kandidatenordner mit geometrie.step (in dieses Fenster ziehen)").strip('"')
    if quelle:
        liste = frage("Mit welchen Kernzahlen? (z. B. 16,32 = zweimal rechnen und vergleichen)",
                      str(cfg.get("hpc.kerne", 32)))
        try:
            kerne_liste = [int(x) for x in liste.replace(";", ",").split(",") if x.strip()]
        except ValueError:
            kerne_liste = []
        testfall(datei, Path(quelle), kerne_liste or None)

    titel("7. Ab jetzt auf dem HPC rechnen?")
    jetzt = str(cfg.get("starccm.ausfuehrung", "lokal"))
    print(f"  Zur Zeit: starccm: ausfuehrung = {jetzt}")
    if ja("Neue Laeufe auf dem HPC rechnen (sonst auf diesem Rechner)?"):
        setze(datei, "starccm", "ausfuehrung", "hpc")
        gut("ausfuehrung = hpc. Im AeroTool unter 'Kerne insgesamt' jetzt z. B. 96 eintragen.")
    elif ja("Auf diesem Rechner rechnen (ausfuehrung = lokal)?"):
        setze(datei, "starccm", "ausfuehrung", "lokal")
        gut("ausfuehrung = lokal")
    print("\nFertig.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
