"""
Zahlenprobe fuer den Stillstandsabbruch und den Abschlussbericht.

Worum es geht
-------------
Ein Schleifenlauf bewertet nicht selbst - das tut die Simulation auf dem
HPC, und die braucht je Kandidat Minuten bis Stunden. Daraus folgen zwei
Dinge, die hier geprueft werden.

1. Der Lauf muss von selbst aufhoeren, wenn sich nichts mehr tut.
   Zwanzig Generationen weiterzurechnen, in denen der Beste stehenbleibt,
   kostet Rechenzeit, die andere in der Warteschlange brauchen. Geprueft
   wird, dass der Abbruch kommt, wenn er kommen soll - und vor allem,
   dass er NICHT kommt, solange der Lauf noch vorankommt. Ein zu frueher
   Abbruch ist der teurere Fehler: Er sieht aus wie ein fertiger Lauf.

2. Am Ende muss etwas dastehen, das man ansehen kann.
   Wer den Lauf nicht selbst gestartet hat - der naechste Jahrgang, der
   Betreuer, das Team - findet in vierhundert Kandidatenordnern nicht,
   was herausgekommen ist. Geprueft wird, dass der Abschlussordner
   entsteht, dass die Bestenliste wirklich verschiedene Entwuerfe
   enthaelt und dass jeder davon fertig exportiert danebenliegt.

Statt der Simulation steht hier eine Rechenvorschrift, deren Verlauf
bekannt ist - nur so laesst sich pruefen, ob der Abbruch an der richtigen
Stelle greift.

Aufruf:  python tools/pruefe_abschluss.py
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import schleife  # noqa: E402
from fse_aero.parametrization import ProfileDNA  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


# ----------------------------------------------------------------------
# Ein Lauf mit vorhersagbarem Verlauf
# ----------------------------------------------------------------------


def fahre(ordner, wertefolge, hoechstens=30, **einstellungen):
    """Faehrt einen Lauf, bei dem die 'Simulation' einer Vorschrift folgt.

    wertefolge(generation, nummer) liefert die Zahl, die in ERGEBNIS.txt
    landet. Damit ist der Verlauf der Guete bekannt, bevor der Lauf
    beginnt - und der Abbruch laesst sich an einer erwarteten Generation
    festmachen statt an einem Gefuehl.
    """
    cfg = schleife.Laufkonfiguration(
        elemente=1, population=int(einstellungen.pop("population", 6)),
        generationen=hoechstens, stroemung_vorfiltern=False, **einstellungen)
    lauf = schleife.Lauf(ordner, DNA)
    lauf.start(cfg)

    generation = 0
    while True:
        generation += 1
        for eintrag in lauf.zustand["population"]:
            ziel = lauf.kandidatenordner(int(eintrag["nummer"]))
            if (ziel / schleife.FLAGGE_FERTIG).exists():
                continue
            schleife.schreibe_ergebnis(
                ziel / schleife.ERGEBNISDATEI,
                {"status": "ok",
                 "abtrieb": wertefolge(generation, int(eintrag["nummer"]))})
            schleife._flagge(ziel, schleife.FLAGGE_FERTIG)
        stand = lauf.naechste_generation()
        if stand["fertig"]:
            return lauf, stand, generation
        if generation > hoechstens + 5:
            raise AssertionError("Der Lauf hoert gar nicht mehr auf.")


def _fehlertext(werte: dict) -> str:
    """Der Text, mit dem ein unbekannter Schluessel abgelehnt wird."""
    try:
        schleife.rechne_ziel("gibtesnicht", werte)
    except schleife.ZielFehler as fehler:
        return str(fehler)
    return ""


print("\nStillstandsabbruch und Abschlussbericht")
print("=" * 62)

DNA = ProfileDNA.load(WURZEL / "data" / "processed" / "profil_dna.npz")
arbeit = Path(tempfile.mkdtemp(prefix="fse_abschluss_"))

# ----------------------------------------------------------------------
print("\n-- Der Abbruch kommt, wenn der Beste stehenbleibt")

# Steigt vier Generationen lang, dann nichts mehr. Bei einem Fenster von
# drei Generationen muss der Lauf in Generation 7 aufhoeren: In den
# Generationen 5, 6 und 7 hat sich nichts mehr getan.
lauf, stand, gefahren = fahre(
    arbeit / "stillstand",
    lambda g, n: 1.0 + 0.2 * min(g, 4) + 0.001 * n,
    hoechstens=30, stillstand_generationen=3, stillstand_schwelle=0.05)

pruefe("der Lauf hoert vor dem Kontingent auf", gefahren < 30,
       f"nach {gefahren} von hoechstens 30 Generationen")
pruefe("und zwar genau dann, wenn das Fenster voll ist", gefahren == 7,
       f"erwartet 7, bekommen {gefahren}")
pruefe("der Grund nennt den Stillstand",
       "Stillstand" in stand["grund"], stand["grund"][:60])
pruefe("er steht auch in lauf.json",
       "Stillstand" in json.loads(
           (lauf.ordner / "lauf.json").read_text(encoding="utf-8")
       ).get("abbruchgrund", ""))
pruefe("der Status sagt es ebenfalls", "Stillstand" in lauf.status())

# ----------------------------------------------------------------------
print("\n-- Er kommt NICHT, solange der Lauf noch vorankommt")
print("   (der teurere Fehler: ein zu frueher Abbruch sieht fertig aus)")

# Steigt in jeder Generation um gut 5 % - der Abbruch darf nie greifen.
lauf_laeuft, stand_laeuft, gefahren_laeuft = fahre(
    arbeit / "laeuft",
    lambda g, n: 1.0 * (1.10 ** g) + 0.001 * n,
    hoechstens=8, stillstand_generationen=3, stillstand_schwelle=0.05)

pruefe("ein steigender Lauf faehrt sein Kontingent aus",
       gefahren_laeuft == 8, f"{gefahren_laeuft} von 8 Generationen")
pruefe("und nennt dann das Kontingent als Grund",
       "Generationen gerechnet" in stand_laeuft["grund"],
       stand_laeuft["grund"])

# ----------------------------------------------------------------------
print("\n-- Abschaltbar, und auch bei negativer Guete richtig")

lauf_aus, stand_aus, gefahren_aus = fahre(
    arbeit / "ohne_abbruch",
    lambda g, n: 1.0 + 0.001 * n,          # steht von Anfang an still
    hoechstens=5, stillstand_generationen=0)
pruefe("stillstand_generationen = 0 schaltet den Abbruch ab",
       gefahren_aus == 5, f"{gefahren_aus} von 5 Generationen trotz Stillstand")

# Bei 'minimieren' ist die Guete das negative Ergebnis. Die Verbesserung
# wird deshalb auf den Betrag bezogen - sonst kehrt sich das Vorzeichen um
# und der Abbruch greift genau falsch herum.
lauf_min, stand_min, gefahren_min = fahre(
    arbeit / "minimieren",
    lambda g, n: 10.0 - 0.5 * min(g, 3) + 0.001 * n,
    hoechstens=30, richtung="minimieren",
    stillstand_generationen=3, stillstand_schwelle=0.02)
pruefe("bei 'minimieren' greift der Abbruch genauso", gefahren_min == 6,
       f"erwartet 6, bekommen {gefahren_min}")
pruefe("die Guete ist dabei negativ",
       lauf_min.zustand["bester"]["guete"] < 0,
       f"{lauf_min.zustand['bester']['guete']:.3f} "
       f"(Ergebnis {-lauf_min.zustand['bester']['guete']:.3f})")

# ----------------------------------------------------------------------
print("\n-- Die Zielgroesse darf eine Formel sein")
print("   (die Simulation liefert rohe Zahlen, gewichtet wird hier)")

werte = {"abtrieb": 2.4, "widerstand": 0.6, "status": "ok",
         "verfahren": "egal"}
for formel, erwartet in (("abtrieb", 2.4),
                         ("abtrieb / widerstand", 4.0),
                         ("abtrieb - 1.5 * widerstand", 1.5),
                         ("abtrieb - max(0, widerstand - 0.5) * 10", 1.4),
                         ("abs(-abtrieb) ** 2", 5.76)):
    try:
        heraus = schleife.rechne_ziel(formel, werte)
        stimmt = abs(heraus - erwartet) < 1e-9
    except Exception as fehler:
        heraus, stimmt = fehler, False
    pruefe(f"'{formel}'", stimmt, f"= {heraus}")

# Was NICHT durchgehen darf. Eine Zielgroesse kommt aus einer
# Konfigurationsdatei, und die liest irgendwann jemand ein, der sie nicht
# geschrieben hat. Hier wird eine Formel ausgerechnet, kein Programm
# ausgefuehrt.
for schlecht, warum in (
    ("auftrieb", "Schluessel gibt es nicht"),
    ("__import__('os').system('echo')", "Programmaufruf"),
    ("abtrieb.__class__", "Attributzugriff"),
    ("open('x')", "fremde Funktion"),
    ("abtrieb / 0", "Division durch null"),
    ("abtrieb ++* 2", "kaputte Formel"),
    ("", "gar nichts angegeben"),
):
    try:
        schleife.rechne_ziel(schlecht, werte)
        abgelehnt = False
    except schleife.ZielFehler:
        abgelehnt = True
    except Exception:
        abgelehnt = False          # irgendein anderer Fehler zaehlt nicht
    pruefe(f"abgelehnt: {warum}", abgelehnt, repr(schlecht)[:40])

pruefe("der Fehlertext nennt die vorhandenen Schluessel",
       "abtrieb" in str(_fehlertext(werte)) and "widerstand" in str(_fehlertext(werte)))

# ----------------------------------------------------------------------
print("\n-- Harte Nebenbedingungen")
print("   (eine Strafe ist ein Handel - eine Nebenbedingung ist keiner)")

werte_eng = {"abtrieb": 2.4, "widerstand": 0.9, "cf_min": 0.0005}
for bedingung, erfuellt, verstoss in (
    ("widerstand < 0.7", False, 0.2857),
    ("widerstand <= 0.9", True, 0.0),
    ("cf_min > 0.001", False, 0.5),
    ("abtrieb / widerstand > 3.5", False, 0.2381),
    ("abtrieb > 1.0", True, 0.0),
):
    haelt, gemessen = schleife.pruefe_bedingung(bedingung, werte_eng)
    pruefe(f"'{bedingung}'", haelt == erfuellt
           and abs(gemessen - verstoss) < 1e-3,
           f"{'haelt' if haelt else 'verletzt'}, Verstoss {gemessen:.4f}")

for schlecht in ("widerstand", "widerstand = 0.7", ""):
    try:
        schleife.pruefe_bedingung(schlecht, werte_eng)
        abgelehnt = False
    except schleife.ZielFehler:
        abgelehnt = True
    pruefe(f"abgelehnt: {schlecht!r} ist kein Vergleich", abgelehnt)

# Der eigentliche Beweis: Haelt die Bedingung den Algorithmus zurueck?
# Gefahren wird eine Vorschrift, bei der mehr Abtrieb zwangslaeufig mehr
# Widerstand kostet - genau der Handel, den eine Strafe eingehen wuerde.
def mit_widerstand(g, n):
    return 1.0 + 0.15 * g + 0.02 * n


def fahre_mit_bedingung(name, bedingungen):
    cfg = schleife.Laufkonfiguration(
        elemente=1, population=8, generationen=6, zielgroesse="abtrieb",
        nebenbedingungen=bedingungen, stroemung_vorfiltern=False,
        stillstand_generationen=0)
    lauf_n = schleife.Lauf(arbeit / name, DNA)
    lauf_n.start(cfg)
    generation = 0
    while True:
        generation += 1
        for eintrag in lauf_n.zustand["population"]:
            ziel = lauf_n.kandidatenordner(int(eintrag["nummer"]))
            if (ziel / schleife.FLAGGE_FERTIG).exists():
                continue
            abtrieb = mit_widerstand(generation, int(eintrag["nummer"]))
            schleife.schreibe_ergebnis(ziel / schleife.ERGEBNISDATEI, {
                "status": "ok", "abtrieb": abtrieb,
                "widerstand": 0.20 * abtrieb ** 2})
            schleife._flagge(ziel, schleife.FLAGGE_FERTIG)
        stand_n = lauf_n.naechste_generation()
        if stand_n["fertig"]:
            return lauf_n


ohne = fahre_mit_bedingung("ohne_grenze", [])
mit = fahre_mit_bedingung("mit_grenze", ["widerstand < 0.7"])

b_ohne = ohne.zustand["bester"]
b_mit = mit.zustand["bester"]
pruefe("ohne Bedingung reisst der Beste die Grenze",
       b_ohne["werte"]["widerstand"] > 0.7,
       f"Widerstand {b_ohne['werte']['widerstand']:.3f}")
pruefe("mit Bedingung haelt er sie ein",
       b_mit["werte"]["widerstand"] < 0.7,
       f"Widerstand {b_mit['werte']['widerstand']:.3f}")
pruefe("und gilt als zulaessig", b_mit.get("zulaessig") is True)
pruefe("er hat dafuer weniger Abtrieb - das ist der Preis",
       b_mit["werte"]["abtrieb"] < b_ohne["werte"]["abtrieb"],
       f"{b_mit['werte']['abtrieb']:.3f} statt "
       f"{b_ohne['werte']['abtrieb']:.3f}")

# Unzulaessige Kandidaten sind nicht gescheitert - sie zaehlen weiter mit.
verlauf_mit = mit.zustand["verlauf"]
pruefe("Verletzer gelten nicht als gescheitert",
       all(v["gescheitert"] == 0 for v in verlauf_mit))
pruefe("sondern werden eigens gezaehlt",
       any(v.get("unzulaessig", 0) > 0 for v in verlauf_mit),
       f"je Generation: {[v.get('unzulaessig') for v in verlauf_mit]}")

# Der Stammbaum muss das festhalten, sonst sieht man es spaeter nicht.
spalten = (mit.ordner / "stammbaum.csv").read_text(
    encoding="utf-8").splitlines()
pruefe("der Stammbaum fuehrt eine Spalte dafuer",
       "zulaessig" in spalten[0] and "verletzt" in spalten[0])
pruefe("und traegt die verletzte Bedingung ein",
       any("widerstand < 0.7" in z for z in spalten[1:]))

bericht_mit = (mit.ordner / schleife.ABSCHLUSSORDNER
               / "bericht.txt").read_text(encoding="utf-8")
pruefe("der Abschlussbericht nennt die Nebenbedingung",
       "Nebenbedingung    widerstand < 0.7" in bericht_mit)
pruefe("und der Bericht ohne Bedingungen sagt das auch",
       "Nebenbedingungen  keine" in (ohne.ordner / schleife.ABSCHLUSSORDNER
                                     / "bericht.txt").read_text(encoding="utf-8"))

# Ein Zielwert, der nur durch Reissen der Grenze erreichbar waere, zaehlt
# nicht als erreicht.
hoch = schleife.Laufkonfiguration(
    elemente=1, population=4, generationen=3, zielgroesse="abtrieb",
    nebenbedingungen=["widerstand < 0.1"], zielwert=1.0,
    stroemung_vorfiltern=False, stillstand_generationen=0)
lauf_h = schleife.Lauf(arbeit / "ziel_trotz_verstoss", DNA)
lauf_h.start(hoch)
generation = 0
while True:
    generation += 1
    for eintrag in lauf_h.zustand["population"]:
        ziel = lauf_h.kandidatenordner(int(eintrag["nummer"]))
        if (ziel / schleife.FLAGGE_FERTIG).exists():
            continue
        schleife.schreibe_ergebnis(ziel / schleife.ERGEBNISDATEI, {
            "status": "ok", "abtrieb": 5.0, "widerstand": 0.9})
        schleife._flagge(ziel, schleife.FLAGGE_FERTIG)
    stand_h = lauf_h.naechste_generation()
    if stand_h["fertig"]:
        break
pruefe("ein Zielwert zaehlt nur fuer einen zulaessigen Entwurf",
       "Generationen gerechnet" in stand_h["grund"], stand_h["grund"][:60])

# ----------------------------------------------------------------------
print("\n-- Zielwert: aufhoeren, wenn es reicht")

lauf_ziel, stand_ziel, gefahren_ziel = fahre(
    arbeit / "zielwert",
    lambda g, n: 1.0 + 0.2 * g + 0.01 * n,
    hoechstens=30, zielwert=1.8, stillstand_generationen=0)
pruefe("der Lauf hoert beim Zielwert auf", gefahren_ziel == 4,
       f"nach {gefahren_ziel} Generationen")
pruefe("und sagt das im Grund", "Zielwert erreicht" in stand_ziel["grund"],
       stand_ziel["grund"][:70])
pruefe("der Beste liegt wirklich darueber",
       lauf_ziel.zustand["bester"]["guete"] >= 1.8,
       f"{lauf_ziel.zustand['bester']['guete']:.4f}")

# Ein unerreichbarer Zielwert darf den Lauf nicht ewig laufen lassen -
# dann greift wieder das Kontingent.
lauf_hoch, stand_hoch, gefahren_hoch = fahre(
    arbeit / "ziel_zu_hoch",
    lambda g, n: 1.0 + 0.01 * n,
    hoechstens=3, zielwert=99.0, stillstand_generationen=0)
pruefe("ein unerreichbarer Zielwert laesst das Kontingent entscheiden",
       gefahren_hoch == 3 and "Generationen gerechnet" in stand_hoch["grund"],
       stand_hoch["grund"])

# Beim Minimieren muss der Zielwert andersherum greifen.
lauf_min2, stand_min2, gefahren_min2 = fahre(
    arbeit / "ziel_minimieren",
    lambda g, n: 10.0 - 0.5 * g - 0.01 * n,
    hoechstens=30, richtung="minimieren", zielwert=8.0,
    stillstand_generationen=0)
pruefe("beim Minimieren greift er von oben", gefahren_min2 == 4,
       f"nach {gefahren_min2} Generationen, "
       f"{stand_min2['grund'][:50]}")

# ----------------------------------------------------------------------
print("\n-- Der Abschlussordner")

abschluss = lauf.ordner / schleife.ABSCHLUSSORDNER
for name in ("bericht.txt", "abschluss.json", "verlauf.png", "bestenliste.png"):
    pruefe(f"{name} ist da", (abschluss / name).exists())

daten = json.loads((abschluss / "abschluss.json").read_text(encoding="utf-8"))
pruefe("der ganze Verlauf steht darin",
       len(daten["verlauf"]) == gefahren, f"{len(daten['verlauf'])} Generationen")
pruefe("der Grund auch", "Stillstand" in daten["abbruchgrund"])
pruefe("es gibt keine Anmerkungen", not daten["hinweise"],
       "; ".join(daten["hinweise"])[:80])

text = (abschluss / "bericht.txt").read_text(encoding="utf-8")
pruefe("der Bericht nennt den Grund im Klartext", "Stillstand" in text)
pruefe("er nennt die Zielgroesse", "abtrieb" in text)
pruefe("er zeigt jede Generation einzeln",
       all(f"\n  {g:3d}  " in text for g in range(1, gefahren + 1)))
pruefe("er sagt, was jetzt zu tun ist", "Was jetzt zu tun ist" in text)

# ----------------------------------------------------------------------
print("\n-- Herkunft: woher kommt ein Kandidat?")
print("   (ohne das ist ein Ergebnis eine Zahl ohne Geschichte)")

import csv  # noqa: E402

stamm_lauf = lauf_laeuft          # der Lauf, der sein Kontingent ausfuhr
stamm_datei = stamm_lauf.ordner / "stammbaum.csv"
pruefe("stammbaum.csv entsteht", stamm_datei.exists())

with stamm_datei.open(encoding="utf-8") as datei:
    zeilen = list(csv.DictReader(datei, delimiter=";"))
pruefe("er hat eine Zeile je Kandidat ueber alle Generationen",
       len(zeilen) == gefahren_laeuft * 6, f"{len(zeilen)} Zeilen")
pruefe("die Kennungen sind eindeutig",
       len({z["kennung"] for z in zeilen}) == len(zeilen))
pruefe("und sortierbar aufgebaut (G01-K01)",
       all(len(z["kennung"]) == 7 and z["kennung"][0] == "G" for z in zeilen))

erste = [z for z in zeilen if z["generation"] == "1"]
spaeter = [z for z in zeilen if z["generation"] != "1"]
pruefe("Generation 1 hat keine Eltern",
       all(z["art"] == "start" and not z["eltern"] for z in erste))
pruefe("jeder spaetere Kandidat hat mindestens einen Elternteil",
       all(z["eltern"] for z in spaeter))

# Ein Kandidat mit sich selbst gekreuzt waere keine Mischung, sondern nur
# Rauschen - und im Stammbaum eine Zeile, die niemand deuten kann.
selbst = [z for z in spaeter if "+" in z["eltern"]
          and z["eltern"].split("+")[0] == z["eltern"].split("+")[1]]
pruefe("niemand wird mit sich selbst gekreuzt", not selbst,
       f"{len(selbst)} Faelle")

# Jeder genannte Elternteil muss es wirklich gegeben haben.
bekannt = {z["kennung"] for z in zeilen}
verwaist = [z["kennung"] for z in spaeter
            for e in z["eltern"].split("+") if e and e not in bekannt]
pruefe("jeder genannte Elternteil existiert auch", not verwaist,
       ", ".join(verwaist[:3]))

arten = {z["art"] for z in spaeter}
pruefe("die Entstehungsart steht dabei",
       arten <= {"elite", "kreuzung", "kopie"} and arten, ", ".join(sorted(arten)))

ordner_k = stamm_lauf.kandidatenordner(3, generation=2)
herkunft = ordner_k / "herkunft.txt"
pruefe("jeder Kandidatenordner traegt eine herkunft.txt", herkunft.exists())
text_h = herkunft.read_text(encoding="utf-8") if herkunft.exists() else ""
pruefe("sie nennt die Kennung", "G02-K03" in text_h)
pruefe("sie nennt die Eltern mit Guete", "Eltern" in text_h and "Guete" in text_h)
pruefe("und sagt, was den Entwurf ausmacht",
       "Was diesen Entwurf ausmacht" in text_h or "Keine Mutation" in text_h)

erbgut_datei = json.loads((ordner_k / "erbgut.json").read_text(encoding="utf-8"))
pruefe("erbgut.json traegt dieselbe Herkunft maschinenlesbar",
       erbgut_datei.get("kennung") == "G02-K03"
       and bool(erbgut_datei.get("herkunft", {}).get("eltern")))

# Die veraenderten Gene muessen Klartext tragen, keine Nummern.
veraendert = erbgut_datei["herkunft"].get("veraendert") or []
pruefe("veraenderte Gene heissen beim Namen",
       all(v.get("groesse") and v.get("element") for v in veraendert),
       f"{len(veraendert)} Gen(e), z.B. "
       + (f"{veraendert[0]['element']} / {veraendert[0]['groesse']}"
          if veraendert else "keines"))

# ----------------------------------------------------------------------
print("\n-- Die Bestenliste")

liste = daten["bestenliste"]
pruefe("sie ist voll", len(liste) == schleife.BESTENLISTE_GROESSE,
       f"{len(liste)} Eintraege")
pruefe("sie ist nach Guete sortiert",
       all(liste[i]["guete"] >= liste[i + 1]["guete"]
           for i in range(len(liste) - 1)))
pruefe("der Erste ist der Beste des Laufs",
       abs(liste[0]["guete"] - lauf.zustand["bester"]["guete"]) < 1e-9,
       f"{liste[0]['guete']:.4f}")

# Fuenfmal derselbe Entwurf waere eine wertlose Liste. Der Abstand wird
# genauso gerechnet wie im Programm: auf die Genspannen normiert.
erbgut = lauf._erbgut()
unten, oben = erbgut.bereiche()
spanne = np.maximum(oben - unten, 1e-9)
genome = [np.array(e["erbgut"], dtype=float) for e in liste]
abstaende = [float(np.linalg.norm((a - b) / spanne)) / np.sqrt(len(spanne))
             for i, a in enumerate(genome) for b in genome[i + 1:]]
pruefe("die Entwuerfe darauf sind wirklich verschieden",
       min(abstaende) >= schleife.MINDESTABSTAND,
       f"kleinster Abstand {min(abstaende):.3f}, verlangt "
       f"{schleife.MINDESTABSTAND}")

pruefe("jeder Eintrag zeigt auf seinen Rohdatenordner",
       all((lauf.ordner / e["ordner"]).is_dir() for e in liste))
pruefe("und auf einen fertigen Export",
       all((abschluss / e["ausgabe"]).is_dir() for e in liste))

platz1 = abschluss / "platz_1"
pruefe("der Export enthaelt die Punktdatei fuers Makro",
       (platz1 / "profil.txt").exists())
pruefe("dazu die Uebersichtsdatei",
       any(p.name.startswith("gen_") for p in platz1.glob("*.txt")))
pruefe("dazu die STEP", (platz1 / "anordnung.stp").exists())
# Der Export ist bewusst auf die STEP eingedampft: ein Ordner voller
# Formate, von denen niemand weiss, welches das richtige ist, hilft
# niemandem - schon gar nicht dem naechsten Jahrgang.
pruefe("und sonst kein zweites Geometrieformat",
       not any(p.suffix.lower() in (".dxf", ".igs", ".iges", ".csv")
               for p in platz1.iterdir()),
       ", ".join(sorted(p.name for p in platz1.iterdir())))

# ----------------------------------------------------------------------
print("\n-- Die Bestenliste ueberlebt einen Neustart")

neu = schleife.Lauf(lauf.ordner, DNA)
neu.laden()
pruefe("sie steht in lauf.json, nicht im Arbeitsspeicher",
       len(neu.zustand["bestenliste"]) == len(liste))

# Ein Lauf aus einer aelteren Fassung kennt den Schluessel noch nicht.
zustand = json.loads((lauf.ordner / "lauf.json").read_text(encoding="utf-8"))
zustand.pop("bestenliste")
alt = lauf.ordner.parent / "alter_lauf"
shutil.copytree(lauf.ordner, alt)
(alt / "lauf.json").write_text(json.dumps(zustand), encoding="utf-8")
veraltet = schleife.Lauf(alt, DNA)
try:
    veraltet.laden()
    geladen = veraltet.zustand["bestenliste"] == []
except Exception as fehler:                          # pragma: no cover
    geladen = f"Ausnahme: {fehler}"
pruefe("ein Lauf ohne Bestenliste laedt trotzdem", geladen is True,
       "" if geladen is True else str(geladen))

# ----------------------------------------------------------------------
print("\n-- Der Bericht laesst sich jederzeit schreiben")

zwischen = arbeit / "zwischenstand"
lauf_offen = schleife.Lauf(arbeit / "laeuft", DNA)
lauf_offen.laden()
dateien = lauf_offen.abschlussbericht(zwischen)
pruefe("auch in einen eigenen Ordner", (zwischen / "bericht.txt").exists(),
       f"{len(dateien)} Dateien und Ordner")

# ----------------------------------------------------------------------
print("\n-- Ohne CAD-Kern bleibt der Bericht trotzdem stehen")
print("   (er ist das Wichtigste und darf nicht an einem Paket haengen)")

ohne_kern = arbeit / "ohne_kern"
# Nicht nur 'OCP' selbst, sondern jedes bereits geladene Untermodul: Ein
# 'from OCP.BRep import ...' findet OCP.BRep sonst weiter im
# Modulverzeichnis und merkt vom Ausfall gar nichts - die Pruefung wuerde
# dann etwas ganz anderes pruefen als das, was draufsteht.
gemerkt = {name: modul for name, modul in sys.modules.items()
           if name == "OCP" or name.startswith("OCP.")}
for name in gemerkt:
    sys.modules[name] = None
sys.modules["OCP"] = None
try:
    lauf_offen.abschlussbericht(ohne_kern)
finally:
    sys.modules.pop("OCP", None)
    sys.modules.update(gemerkt)

pruefe("bericht.txt entsteht auch ohne Kern",
       (ohne_kern / "bericht.txt").exists())
pruefe("die Punktdateien fuers Makro ebenso",
       (ohne_kern / "platz_1" / "profil.txt").exists())
pruefe("die STEP fehlt jetzt wirklich",
       not (ohne_kern / "platz_1" / "anordnung.stp").exists())
pruefe("und eine Notiz sagt, warum",
       (ohne_kern / "platz_1" / "ANORDNUNG_STP_FEHLT.txt").exists())
notiz = (ohne_kern / "platz_1" / "ANORDNUNG_STP_FEHLT.txt")
pruefe("die Notiz nennt den Befehl zum Nachinstallieren",
       notiz.exists() and "pip install cadquery-ocp" in notiz.read_text(
           encoding="utf-8"))
pruefe("der Kern ist danach wieder da",
       __import__("OCP") is not None)

# ----------------------------------------------------------------------
print("\n-- Ueber die Befehlszeile")

vorgang = subprocess.run(
    [sys.executable, "-m", "fse_aero.cli", "schleife", "bericht",
     "--ordner", str(lauf.ordner)],
    cwd=WURZEL, capture_output=True, text=True, timeout=600)
pruefe("'schleife bericht' laeuft durch", vorgang.returncode == 0,
       (vorgang.stderr or "").strip().splitlines()[-1][:80]
       if vorgang.returncode else "")
pruefe("und nennt die geschriebenen Dateien",
       "bericht.txt" in vorgang.stdout)

vorgang_status = subprocess.run(
    [sys.executable, "-m", "fse_aero.cli", "schleife", "status",
     "--ordner", str(lauf.ordner)],
    cwd=WURZEL, capture_output=True, text=True, timeout=600)
pruefe("'schleife status' zeigt den Abschluss",
       "Abgeschlossen" in vorgang_status.stdout
       and "Stillstand" in vorgang_status.stdout)

# Wie das Ende eines Laufs nach aussen gemeldet wird, haengt davon ab,
# wer fragt.
#
# Das Bash-Skript sieht nur die Bildschirmausgabe und sucht darin nach
# einer Zeile. Aendert sich deren Wortlaut, laeuft die Schleife auf dem
# Rechenknoten endlos weiter - deshalb steht sie hier unter Beobachtung.
quelle = (WURZEL / "fse_aero" / "cli.py").read_text(encoding="utf-8")
pruefe("die Abbruchzeile steht noch im Programm", "Lauf abgeschlossen" in quelle)
pruefe("und schleife.sh sucht genau danach",
       "Lauf abgeschlossen" in (WURZEL / "tools" / "schleife.sh").read_text(
           encoding="utf-8"))

# Alles auf der Python-Seite - das Werkzeug, das Studienfenster - fragt
# nicht den Text, sondern den Rueckgabewert. Das ist der belastbarere
# Vertrag, und genau der wird hier nachgesehen.
pruefe("der Rueckgabewert sagt es ebenfalls", stand.get("fertig") is True,
       f"fertig = {stand.get('fertig')}")
pruefe("mit Grund dabei", bool(stand.get("grund")))
pruefe("und der Treiber reicht ihn unveraendert durch",
       "ergebnis.get(\"fertig\")" in (
           WURZEL / "fse_aero" / "treiber.py").read_text(encoding="utf-8"))

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
if bestanden == len(ergebnisse):
    shutil.rmtree(arbeit, ignore_errors=True)
else:
    print(f"Arbeitsordner bleibt stehen: {arbeit}")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
