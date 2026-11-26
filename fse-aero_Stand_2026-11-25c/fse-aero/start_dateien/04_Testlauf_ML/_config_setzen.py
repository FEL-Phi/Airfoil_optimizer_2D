"""Traegt Star-CCM+, Basis-Sim, Kerne, Lizenz und Ablage in
config/default.yaml des Werkzeugs ein. Wird von
Schritt5_Mini-Studie_starten.bat aufgerufen.

Aendert nur Zeilen im Abschnitt starccm: (fehlt eine Zeile, wird sie dort
angehaengt) - bis auf eine Ausnahme: Steht unter bauraum: noch
tiefe_mm: 625, 600 oder 550 (alte Vorgaben), wird daraus 580 (Entscheidung
Marco 18.11.2026 mittags: T 2.1.3 gilt nur bei Geradeausstellung, 45 mm
Reserve fuer Endplatte, 3D-Form und Toleranz).

Aufruf:  _config_setzen.py CONFIG PROGRAMM SIMDATEI KERNE
                           [LIZENZDATEI | PODKEY  [LIZENZSERVER  [ABLAGE]]]

LIZENZDATEI (seit 13.11.2026): Pfad zur Datei mit den Power-on-Demand-
Schluesseln (je Zeile einer, optional mit Anzahl dahinter). Sie wird als
lizenz_datei eingetragen, gleichzeitig wird auto - das Werkzeug liest
die Schluessel selbst und rechnet so viele Kandidaten gleichzeitig, wie
die Datei Plaetze hat. Ein frueher in zusatz: eingetragener Schluessel
wird dabei entfernt, damit er nicht in der Konfiguration stehen bleibt.

PODKEY (alter Weg): der Schluessel selbst kommt in die Zeile zusatz:.

ABLAGE: fertige Kandidaten werden dorthin kopiert (SharePoint), lokal
bleiben nur die kleinen Dateien.

Die Datei config/default.yaml liegt nur auf diesem Rechner, nicht in
SharePoint."""
import os
import re
import sys
from pathlib import Path

datei, programm, simdatei, kerne = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
lizenz = sys.argv[5].strip() if len(sys.argv) > 5 else ""
server = (sys.argv[6].strip() if len(sys.argv) > 6 else "") or "1999@flex.cd-adapco.com"
ablage = sys.argv[7].strip() if len(sys.argv) > 7 else ""

lizenzdatei = lizenz if lizenz and Path(lizenz).is_file() else ""
podkey = "" if lizenzdatei else lizenz


def pfad(p):
    return '"' + os.path.normpath(p).replace("\\", "/") + '"'


def liste_lesen(wert):
    return [a or b or c for a, b, c in
            re.findall(r'"([^"]*)"|\'([^\']*)\'|([^,\[\]\s]+)', wert)]


def ohne_lizenz(alte):
    behalten, i = [], 0
    while i < len(alte):
        if alte[i] in ("-podkey", "-licpath"):
            i += 2
            continue
        if alte[i] != "-power":
            behalten.append(alte[i])
        i += 1
    return behalten


def liste_schreiben(eintraege):
    return "[" + ", ".join('"' + x + '"' for x in eintraege) + "]"


def zusatz_neu(alter_wert):
    rest = ohne_lizenz(liste_lesen(alter_wert))
    if podkey:
        return liste_schreiben(["-power", "-podkey", podkey, "-licpath", server] + rest)
    return liste_schreiben(rest)


werte = [("programm", '"' + programm.replace("\\", "/") + '"'),
         ("simdatei", '"' + simdatei.replace("\\", "/") + '"'),
         ("kerne", str(int(kerne)))]
if podkey or lizenzdatei:
    werte.append(("zusatz", None))          # None = aus dem alten Wert bauen
if lizenzdatei:
    werte += [("lizenz_datei", pfad(lizenzdatei)), ("lizenzserver", server),
              ("gleichzeitig", "auto")]
if ablage:
    werte.append(("ablage", pfad(ablage)))

zeilen = datei.read_text(encoding="utf-8").splitlines(keepends=True)
im_abschnitt = False
ende_abschnitt = None
gesetzt = set()
for i, z in enumerate(zeilen):
    if re.match(r"^\S", z):
        if im_abschnitt and ende_abschnitt is None:
            ende_abschnitt = i
        im_abschnitt = z.startswith("starccm:")
        continue
    if not im_abschnitt:
        continue
    for schluessel, wert in werte:
        m = re.match(r"^(\s+" + schluessel + r":\s*)([^#\n]*?)(\s*#.*)?(\r?\n)?$", z)
        if m:
            if wert is None:
                wert = zusatz_neu(m.group(2))
            kommentar = (m.group(3) or "").rstrip("\r\n")
            ende = m.group(4) or "\n"
            zeilen[i] = m.group(1) + wert + (("   " + kommentar.strip()) if kommentar else "") + ende
            gesetzt.add(schluessel)
if im_abschnitt and ende_abschnitt is None:
    ende_abschnitt = len(zeilen)

# Was im Abschnitt starccm: noch fehlt (aeltere default.yaml), anhaengen.
fehlende = [(k, w) for k, w in werte if k not in gesetzt and w is not None]
if fehlende and ende_abschnitt is not None:
    einfuegen = [f"  {k}: {w}\n" for k, w in fehlende]
    # vor Leerzeilen am Abschnittsende einfuegen
    stelle = ende_abschnitt
    while stelle > 0 and not zeilen[stelle - 1].strip():
        stelle -= 1
    if stelle > 0 and not zeilen[stelle - 1].endswith("\n"):
        zeilen[stelle - 1] += "\n"
    zeilen[stelle:stelle] = einfuegen
    gesetzt |= {k for k, _w in fehlende}

# Bauraum: alte Vorgaben 625/600/550 mm auf 580 mm (eigene andere Werte bleiben)
im_bauraum = False
for i, z in enumerate(zeilen):
    if re.match(r"^\S", z):
        im_bauraum = z.startswith("bauraum:")
        continue
    if im_bauraum:
        m = re.match(r"^(\s+tiefe_mm:\s*)(?:625|600|550)(\.0*)?([ \t][^\r\n]*)?(\r?\n)?$", z)
        if m:
            zeilen[i] = m.group(1) + "580" + (m.group(3) or "") + (m.group(4) or "\n")
            print("config/default.yaml: Bauraum-Laenge -> 580 mm")
datei.write_text("".join(zeilen), encoding="utf-8")

noetig = {k for k, _w in werte}
fehlt = noetig - gesetzt
zusatz_text = ""
if lizenzdatei:
    zusatz_text = " (Lizenz aus " + os.path.basename(lizenzdatei) + ", gleichzeitig: auto)"
elif podkey:
    zusatz_text = " (mit Lizenz)"
if ablage:
    zusatz_text += "; Ablage: " + os.path.normpath(ablage)
print("config/default.yaml: " + ("eingetragen" if not fehlt else "NICHT gefunden: " + ", ".join(sorted(fehlt)))
      + zusatz_text)
sys.exit(1 if fehlt else 0)
