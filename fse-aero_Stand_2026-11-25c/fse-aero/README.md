# FSE Aero — Profil-Parametrisierung

Werkzeug zur automatisierten Profilauswahl für die Baugruppe Aerodynamik.
Methodisch angelehnt an das Vorgehen von Porsche beim 919 Hybrid Evo:
aus einer großen Profildatenbank wird per Dimensionsreduktion eine
„Profil-DNA" gelernt, sodass jedes Profil durch wenige Zahlen beschrieben
und jede Zahlenkombination zu einem neuen Profil wird.

**Stand: Stufe 1 fertig.** Das Programm liest die Datenbank ein, lernt die
Parametrisierung, zeigt sie in einer Live-Ansicht mit Reglern und kann daraus
neue Profile erzeugen. Strömungsberechnung und Optimierung folgen in Stufe 2
und 3 (siehe unten).

Ein Profil wird durch **13 Parameter** beschrieben:
**1–12** sind die aus der Datenbank gelernten Grundformen, **13** ist die
Hinterkantendicke. Parameter 13 ist bewusst nicht gelernt, sondern eine
Fertigungsvorgabe — dazu unten mehr.

---

## Was das Programm leistet

Ein Flügelprofil besteht zunächst aus 200 Zahlen (je 100 Punkte oben und
unten). Die allermeisten Kombinationen dieser 200 Zahlen ergeben aber gar
kein sinnvolles Profil — echte Profile liegen alle in einem viel kleineren
Bereich. Das Programm findet diesen Bereich und beschreibt ihn durch wenige
Parameter.

Ergebnis mit 2168 Profilen der UIUC-Datenbank:

| Anzahl Formparameter | erfasste Formvielfalt |
|---|---|
| 4 | 98,5 % |
| 5 | 99,2 % |
| 6 | 99,6 % |
| 10 | 99,9 % |
| 12 | 99,95 % |

Mit 12 Formparametern liegt die typische Abweichung vom Originalprofil bei
**0,11 % der Sehnenlänge** — bei 300 mm Profiltiefe sind das 0,3 mm.

Die ersten Parameter haben dabei eine anschauliche Bedeutung, die das
Programm selbst aus den Daten gelernt hat (keine Vorgabe):

| Parameter | Anteil | bewirkt geometrisch |
|---|---|---|
| 1 | 51,4 % | Profildicke |
| 2 | 41,4 % | Wölbung |
| 3 | 3,1 % | Lage der dicksten Stelle |
| 4 | 2,6 % | Verteilung der Wölbung (vorn/hinten) |
| 5–12 | < 1 % | Feinform an Nase und Hinterkante |
| 13 | — | Hinterkantendicke (Fertigungsvorgabe, nicht gelernt) |

### Parameter 13: die Hinterkantendicke

Aerodynamisch ist eine scharfe Hinterkante ideal, fertigungstechnisch ist sie
unmöglich — ein CFK-Laminat braucht dort eine Mindestdicke. Genau diesen
Kompromiss macht Parameter 13 steuerbar.

Damit der Regler wirklich unabhängig wirkt, wird die Hinterkantendicke beim
Einlesen aus jedem Profil **herausgerechnet**: Gelernt werden nur Formen mit
geschlossener Hinterkante, die Dicke kommt danach über Parameter 13 wieder
dazu. Ohne diesen Schritt steckte sie doppelt im Modell — einmal gelernt und
einmal geregelt — und die Regler würden sich gegenseitig verstellen.

Die Änderung wird über die Verteilungsfunktion x² eingebracht: an der Nase
null, zur Hinterkante hin voll wirksam. Nachgemessen am NACA 2412:

| eingestellt | gemessen | max. Dicke | Änderung vor x = 0,5 |
|---|---|---|---|
| 0,0 % | 0,00 % | 12,00 % | 0,000 % |
| 1,0 % | 1,00 % | 12,08 % | 0,121 % |
| 3,0 % | 3,00 % | 12,28 % | 0,363 % |

Der Sollwert wird exakt getroffen, die vordere Profilhälfte bleibt praktisch
unberührt, und die 12 Formparameter ändern sich dabei nicht (Abweichung in
der Größenordnung der Rechengenauigkeit, 10⁻¹⁶).

Der einstellbare Bereich steht in `config/default.yaml` unter
`hinterkante_max` und ist bewusst eine Fertigungsentscheidung, keine
Eigenschaft der Datenbank. Voreingestellt sind 3 % der Sehne — bei 300 mm
Profiltiefe also 9 mm.

---

## Installation

Der CAD-Kern `cadquery-ocp` ist keine Nebensache: Ohne ihn gibt es keinen
STEP-Export, keinen Abgleich und keine Optimierungsschleife. Er steckt in
`requirements.txt`, ist aber rund 400 MB groß — wer nur `pip install numpy`
gemacht hat, merkt sein Fehlen erst beim Export.

```bash
pip install -r requirements.txt
python tools/pruefe_alles.py      # sagt sofort, wenn etwas fehlt
```

Voraussetzung ist Python 3.10 oder neuer.

```bash
pip install -r requirements.txt
```

Mehr ist nicht nötig — das Programm muss nicht installiert werden, es läuft
direkt aus dem Projektordner. Damit funktioniert es unverändert auf einem
Windows-Rechner und auf dem Linux-HPC.

## Bedienung

Alle Befehle werden **im Projektordner** ausgeführt:

```bash
python -m fse_aero.cli alles          # alle drei Schritte nacheinander
```

Oder einzeln:

```bash
python -m fse_aero.cli aufbereiten    # Schritt 1: Rohdaten einlesen und prüfen
python -m fse_aero.cli lernen         # Schritt 2: Profil-DNA lernen
python -m fse_aero.cli auswerten      # Schritt 3: Diagramme erzeugen
python -m fse_aero.cli info           # Zusammenfassung des Modells
```

### Die Kette ins CAD und zurück

Der Flügel wird nicht als fertige Geometrie ins CAD gegeben, sondern als
Punktliste plus Maße — dann kann das CAD-Modell daraus jedes Mal neu
aufgebaut werden, statt eine Fläche zu übernehmen, an der sich nichts mehr
ändern lässt.

```bash
python -m fse_aero.cli cad --elemente 3
```

schreibt genau zwei Sorten Datei, und mehr sollen es auch nicht werden:

- **`profil.txt`** — die Punkte, zwei Spalten x und y, 199 Zeilen, auf
  Sehnenlänge 1 normiert, Nase im Ursprung. Mit `--mit-z` kommt eine dritte
  Spalte aus Nullen dazu; die verlangt „Einfügen → Kurve → Kurve durch
  XYZ-Punkte", der einzige Importweg, der ohne Makro auskommt. Der Name bleibt in jedem
  Kandidatenordner derselbe, damit die Skizze im CAD einmal daran gehängt
  wird und dann für jeden Kandidaten passt. Bei mehreren Elementen wird
  durchnummeriert.
- **`gen_03_kandidat_07.txt`** — die Übersicht. Oben die Maße in ganzen
  Millimetern zum Anschauen, unten dieselben Werte genau, damit Makro und
  Abgleich daraus lesen. Der Dateiname sagt, aus welcher Generation das
  Profil stammt — das erkennt man also auch noch, wenn die Datei allein
  irgendwo herumliegt.

Alles bleibt in der Ebene: keine Spannweite, keine Austragung, kein Körper.
Gerechnet wird zweidimensional. Das SolidWorks-Makro dazu liegt in
`tools/makros/FSE_Fluegel.swb`; wie es eingerichtet wird, steht daneben in
`LIESMICH_MAKRO.txt`.

### Die STEP ohne CAD

Für die zweidimensionale Rechnung braucht es aus dem Profil nichts weiter
als eine ebene Fläche. Das kann der CAD-Kern, der ohnehin im Programm steckt
(OpenCascade), selbst:

```bash
python -m fse_aero.cli geometrie <Kandidatenordner>
```

B-Spline exakt durch alle 199 Punkte, Gerade über die stumpfe Hinterkante,
daraus eine ebene Fläche, geschrieben als STEP AP214 in Millimetern — rund
37 kB je Profil. Anschließend wird gleich nachgemessen.

**Bezugspunkt:** In jeder STEP liegt der vorderste Punkt des Hauptelements
(nach dem Anstellen) genau auf (0, 0, 0) — bei jedem Kandidaten derselbe
Punkt, das erleichtert das Parametrisieren und den Einbau ins
Fahrzeug-CAD. Ein Slat liegt dann bei negativem x. Auf die richtige Höhe
über der Straße kommt der Flügel erst in Star-CCM+ (siehe *Der Bauraum*).

Am kürzesten geht beides in einem Befehl:

```bash
python -m fse_aero.cli cad --elemente 1 --step
```

Das schreibt Punktdatei, Übersicht und STEP und misst sie gleich nach.

Damit läuft die ganze Optimierungsschleife ohne SolidWorks, also auch auf
dem HPC:

```bash
HAKEN_CAD=cad_python.sh tools/schleife.sh laeufe/v1
```

SolidWorks bleibt für das, wofür ein CAD da ist: den richtigen Flügel mit
Endscheiben, Anbindung und Wandstärke.

### Was der Export schreibt

Genau eine Datei:

```bash
python -m fse_aero.cli exportieren --elemente 3
# -> outputs/export/anordnung.stp
```

Ohne Spannweite sind das ebene Flächen, mit `--spannweite` ausgetragene
Körper. IGES, DXF, CSV und die Konfigurationsdatei lagen hier früher
daneben und sind bewusst weg: Im Team läuft SolidWorks, und SolidWorks
nimmt die STEP. Ein Ordner mit sieben Formaten, von denen niemand weiß,
welches das richtige ist, hilft niemandem — am wenigsten dem Jahrgang, der
das hier übernimmt.

Was das Makro und der Abgleich brauchen, kommt nicht von hier, sondern aus
`python -m fse_aero.cli cad`: die Punktdateien und die Übersicht.

### Die Schleife ohne Bash

`tools/schleife.sh` gehört auf den Rechenknoten. Für einen Probelauf am
eigenen Rechner — auch unter Windows — gibt es denselben Treiber in Python:

```bash
python tools/schleife.py laeufe/probe --cad python --cfd panel \
       --elemente 1 --population 6 --generationen 3
```

`--cad python` baut die STEP über den eingebauten CAD-Kern, `--cfd panel`
bewertet mit dem eingebauten Panelverfahren. Damit läuft die vollständige
Kette in wenigen Minuten durch — ohne CAD, ohne Star-CCM+, ohne
Rechenknoten — und man sieht, ob der Algorithmus tatsächlich besser wird:

```
Gen   1  bester    1.1827   mittel    0.8504
Gen   2  bester    1.1982   mittel    1.1603
Gen   3  bester    1.1982   mittel    1.1842
```

Diese Zahlen sind reibungsfrei gerechnet. Sie beweisen die Maschinerie,
nicht den Flügel — die Entscheidung fällt in der Simulation. Deshalb
schreibt die Bewertung das auch in jede `ERGEBNIS.txt` hinein.

Im Ernstfall bekommt derselbe Treiber die echten Haken:

```bash
python tools/schleife.py laeufe/v1 \
       --cad tools/haken/cad.sh --cfd tools/haken/cfd.sh
```

Beide Treiber schreiben denselben Zustand in `lauf.json` — ein Lauf, der
hier begonnen wurde, lässt sich auf dem Rechenknoten fortsetzen.

### Mit Star-CCM+ bewerten

Die echte Bewertung macht Star-CCM+ (Version 2606) in 2D. Das Werkzeug
startet es für jeden Kandidaten einmal ohne Oberfläche:

```
starccm+ -batch tools/makros/FseFall.java -np 6 basis.sim
```

Den Kandidatenordner bekommt das Makro über die Umgebungsvariable
`FSE_FALL`. Es importiert `geometrie.step`, hängt das neue Profil als
`Airfoil_Master` in die Basis-Simulation, stellt es auf die Höhe
(`nase_ueber_strasse_mm`), vernetzt, misst die Höhe nach, rechnet und
schreibt `ERGEBNIS.txt` zurück (Einzelheiten: Kopf von
`tools/makros/FseFall.java`).

Die Basis-Simulation ist seit 11.11.2026 die **leere** Datei des Teams,
`2D_Sim_Basis_ML_leer.sim`: Physik, Netz-Regeln, Reports und Ablauf
eingerichtet, aber kein Profil darin. Bevor das Makro Zeit ins Vernetzen
steckt, prüft es die Basis: Messen `Cl` und `Cd` nur am Rand `Airfoil`?
Rechnen `Cl`, `Cd` und die Feldfunktion *Pressure Coefficient* mit
derselben Referenzgeschwindigkeit und -dichte, und ist das die
Geschwindigkeit am `Inlet`? Beides war in früheren Basis-Sims falsch und
fällt in den Zahlen nicht auf, weil alle Kandidaten gleich falsch wären.
Die Bezugswerte stehen zur Kontrolle in jeder `ERGEBNIS.txt`
(`v_ref_m_s`, `rho_ref_kg_m3`, `a_ref_m2`).

Einrichten in `config/default.yaml`, Abschnitt `starccm:` — Pfad zu
`starccm+.bat`, Pfad zur `basis.sim`, Kerne, Zeitlimit.

**Lizenz (Power-on-Demand):** `lizenz_datei:` zeigt auf eine Textdatei auf
diesem Rechner (nie SharePoint), je Zeile ein Schlüssel, dahinter optional,
wie viele Rechnungen er gleichzeitig tragen darf:

```
# FSE Lizenzen
AAAA-BBBB-CCCC-DDDD
EEEE-FFFF-GGGG-HHHH  4
```

Jede Rechnung nimmt sich einen freien Platz und gibt ihn danach zurück; mit
`gleichzeitig: auto` rechnen so viele Kandidaten parallel, wie Plätze da sind
— höchstens so viele, wie die Kerne für `kerne` je Rechnung reichen. In
`star.log` steht nur die Nummer des Schlüssels, nie der Schlüssel. Der alte
Weg (`zusatz: ["-power", "-podkey", "<Key>", "-licpath", "…"]`) geht weiter;
mit `lizenz_datei` werden diese Angaben aus `zusatz` ignoriert.

**Ablage (SharePoint):** `ablage:` zeigt auf einen Ordner, z. B. den
synchronisierten SharePoint-Ordner `02_Simulation/06_Studien_ML`. Gerechnet
wird weiter lokal (Star-CCM+ und OneDrive vertragen sich nicht beim
Schreiben); jeder fertige Kandidat wird danach vollständig dorthin kopiert,
lokal bleiben nur `ERGEBNIS.txt`, Flaggen und kleine Textdateien (wenige KB).
Unter Windows wird die Ablage auf „Nur online verfügbar" gesetzt, damit
OneDrive den Platz nach dem Hochladen freigibt. Ist die Ablage nicht
erreichbar, bleibt der Kandidat lokal und wird nach der Generation
nachgeholt. Einzelheiten: `fse_aero/ablage.py`.

**Ablösung:** Das Makro misst `rueckstroemung` — den Anteil der
Profiloberfläche, an dem die Wandschubspannung nach vorn zeigt (die Luft
strömt dort zurück). Etwas davon gibt es an jeder Nase vom Staupunkt bis
zur Vorderkante; abgelöste Flaps liegen deutlich darüber. Als harte Grenze:
`--nebenbedingung "rueckstroemung < 0.10"` (Grenze an den eigenen Testfällen
festlegen).

**Strömung, die nicht zur Ruhe kommt** (Cl oder Cd schwanken über die letzten
200 Schritte um mehr als 5 %, typisch bei Ablösung mit Wirbelablösung): Seit
13.11.2026 kein Fehlschlag mehr. Das Makro schreibt `status = ok`,
`stationaer = nein` und die Mittelwerte; die Schleife behandelt
`cl_streuung < 0.05` und `cd_streuung < 0.05` automatisch als
Nebenbedingungen (`Laufkonfiguration.schwankung_max`, `None` schaltet ab).
Solche Entwürfe stehen hinter allen ruhigen, bleiben aber im Wettbewerb.

**Residuen** (seit Makro V23, 19.11.2026, Wunsch Phi): Das Makro sucht den
Residuen-Plot der Basis-Sim und legt `residuen.csv` (alle Iterationen) und
`Bilder/Residuen/residuen.png` (1920 × 1080) in den Kandidatenordner. In
`ERGEBNIS.txt` stehen die Endwerte als `residuum_<name>` (z. B.
`residuum_continuity`), dazu `residuum_max`, `residuum_max_name` und
`residuen = ok | fehlen | leer | fehler`. Weil alle Winkel in einer
Simulation rechnen, gelten die Residuen für alle Winkel gemeinsam. Mit
`RESIDUUM_GRENZE` oben im Makro (Standard 0 = aus) zählt ein Kandidat nur
noch als `konvergiert = ja`, wenn zusätzlich `residuum_max` darunter liegt.
Im AeroTool erscheint das Bild als Bildart „Residuen“.

**AeroTool, Reiter „Neuer Lauf“** (seit 19.11.2026 abends): Läufe mit
Phis Framework werden im AeroTool eingestellt und gestartet, nicht mehr
über eine eigene .bat je Lauf. Links stehen die Einstellungen: Elemente,
Ziel, Sweep, Population, Grenzen, Basis-Sim, Kerne. „Anlegen und
Startgeneration erzeugen“ legt das Projekt an (`fse_aero/dd_lauf.py`) und
zeigt alle Entwürfe der ersten Generation, bevor gerechnet wird. Jeder
Entwurf lässt sich neu würfeln, durch den Startentwurf ersetzen oder durch
einen schon gerechneten Flügel (Ordner mit `erbgut.json`). Die Auswahl steht
in `startgeneration.json`; `fse_aero/dd_baubar.py` übergibt genau diese
Entwürfe an Phis Framework als erste Generation. „Lauf starten“ öffnet
`04_Testlauf_ML/DD_Lauf_starten.bat` in einem eigenen, minimierten Fenster.
Die Ausgabe geht in `konsole.log`, deshalb hält ein Klick ins Fenster den
Lauf nicht mehr an. Rechts zeigt das Tool Fortschritt, Restzeit und
Protokoll, dazu „Abbrechen“ und „Ergebnisse ansehen“.

**Winkel relativ zum Nachbarn** (seit 19.11.2026 abends, Entscheidung Marco):
Das Hauptelement hat seinen eigenen Anstellwinkel (−5 bis 20°). Jeder Flap
steht um 5 bis 35° steiler als das Element davor, ein Slat um −35 bis +5°
gegenüber dem Element dahinter (`optimize.Grenzen.winkel_relativ`). So ist
jeder Entwurf eine Kaskade. Dieselbe Geometrie wird nur anders beschrieben,
aber die Gen-Namen ändern sich (`E3_Flap_1_Winkel_zum_Vorgaenger_grad`).
Neu sind auch engere Grenzen: Spalt 3 bis 15 mm, Overlap 0 bis 25 mm. Der
erste Lauf mit Slat hatte Spalte bis 29 mm und Overlaps bis 50 mm, die
Elemente schwebten dort frei. Alte Läufe (`winkel_relativ` fehlt) rechnen
weiter absolut.

**AeroTool und Läufe aus Phis Framework** (seit 19.11.2026): Das AeroTool
zeigt auch Läufe `<Datum>_Optimization` aus dem `dd_framework`. Es findet sie
selbst unter `dd_framework/02_Projekte/<Projekt>/`. Einen kopierten Lauf, z. B.
im SharePoint, öffnet man über „Ordner öffnen …“. Wählt man dabei den
Projektordner, nimmt das Tool den neuesten Lauf darin. Zulässigkeit, C_D und
Verstoß kommen aus `03_Ergebnisse/evaluations.csv`. Die Kennung `G03-K04`
steht für `OPT_G003_CHILD_0004`.

**AeroTool, zwei Varianten vergleichen** (neu gebaut am 19.11.2026 abends):
Mit `A` merkst du dir eine Variante als A und gehst dann mit ← → zu einer
anderen. Standard ist die Ansicht nebeneinander: links A, rechts die
aktuelle Variante, beide mit Bildart, Winkel und Ausschnitt.
- `V` schaltet auf „einzeln“. Dann wechselt die Leertaste das Bild und die
  Kennwerte rechts zwischen A und der aktuellen Variante. Vorher wechselte
  nur das Bild, und rechts standen weiter die Zahlen der aktuellen Variante.
- Rechts oben steht die Tabelle „Vergleich mit A“: Abtrieb, Cd und
  Abtrieb/Cd mit dem Unterschied in Prozent, grün heißt besser als A. Darunter
  steht nur die Geometrie, die sich unterscheidet.
- Die Bildart „Profile übereinander“ legt die beiden Umrisse aufeinander. Sie
  werden aus `erbgut.json` und `lauf.json` bzw. `aufbau.json` des Laufs gebaut.
- A bleibt gemerkt, auch wenn du die Studie wechselst. `Esc` beendet den
  Vergleich.
- Zoom geht mit dem Mausrad, die Ansicht verschiebst du durch Ziehen; beide
  Bilder bewegen sich dabei gemeinsam. Der Zoom bleibt beim Blättern stehen.
  Doppelklick oder `0` zeigt wieder das ganze Bild.
- Der selbst gewählte Anstellwinkel bleibt auch dann gewählt, wenn du
  zwischendurch die Netzdetails ansiehst.

**AeroTool, Bilder weitergeben und Verlauf** (19.11.2026, Zip 19g):
- `Strg+C` kopiert das Bild so, wie man es sieht: mit Zoom, Beschriftung und
  beim Vergleich beide Bilder. `Strg+S` speichert es als PNG mit einem
  sprechenden Namen, z. B. `A_G03-K03_vs_G03-K05_Velocity_-2.0grad_nah.png`.
- Rechtsklick ins Bild: Originalbild in voller Auflösung kopieren oder
  öffnen, Ordner der Variante öffnen.
- Reiter Verlauf:
  - Ein Klick auf einen Punkt wählt die Variante, ein Doppelklick zeigt ihre
    Bilder.
  - Oben lassen sich die Ergebnisbilder aus Phis Framework wählen
    (`03_Ergebnisse/*.png`, z. B. Convergence.png).
- Fehler behoben: Der Verlauf stürzte ab, wenn eine Generation gar kein
  Ergebnis hatte, z. B. weil alle ihre Varianten Fehler hatten.
- Die F1-Hilfe lässt sich rollen, wenn das Fenster niedrig ist.
- Neu laden (Zip 19h): Das AeroTool schaut alle 20 Sekunden nach, ob neue
  Ergebnisse da sind. Dafür liest es nur Zeitstempel und prüft, welche
  Varianten schon ein ERGEBNIS.txt haben. Hat sich etwas geändert, lädt es
  den Lauf neu und behält dabei Generation, Variante, A, Bildart und Zoom.
  Stand man auf der neuesten Generation, geht es mit der neuen weiter. Von
  Hand geht es mit `F5` oder dem Knopf „↻ Neu laden“. Auf dem Sim-PC liest
  das Tool den Lauf direkt aus dem lokalen Ordner, dafür muss nichts im
  SharePoint liegen.

**Lizenzen und Kerne im Reiter „Neuer Lauf“** (19.11.2026, Zip 19i):
- Unter RECHNUNG → „Lizenzen …“ trägst du die Power-on-Demand-Schlüssel ein,
  jeweils mit der Zahl der Rechnungen, die ein Schlüssel gleichzeitig tragen
  darf.
  - Gespeichert wird nur auf diesem Rechner, in
    `%USERPROFILE%\FSE_Testlauf\lizenz_podkey.txt`. Das ist dieselbe Datei,
    die `_lizenz.bat` liest.
  - Angezeigt werden nur die letzten 4 Zeichen eines Schlüssels.
- „Kerne insgesamt“: Das Tool verteilt die Kerne gleichmäßig
  (`dd_lauf.verteilung`). Es laufen so viele Rechnungen gleichzeitig, wie
  Lizenzplätze da sind und Kerne reichen, mit mindestens 2 Kernen je
  Rechnung. Beim Start wird `simulation.max_parallel_simulations` in die
  config.json geschrieben, und jede Rechnung bekommt ihre Kerne.
  - Beispiele: 4 Kerne und 1 Platz → 1 × 4; 8 Kerne und 3 Plätze → 3 × 2;
    192 Kerne und 6 Plätze → 6 × 32.
- Lizenzplätze über Prozessgrenzen: Mit Phis Framework ist jeder Kandidat
  ein eigener Prozess. Deshalb sperrt jeder Kandidat seinen Platz mit einer
  Sperrdatei (`FSE_Testlauf\lizenz_plaetze\platz_NN.lock`, Sperre des
  Betriebssystems). Vorher hätten zwei gleichzeitige Kandidaten denselben
  Schlüssel genommen. In den Sperrdateien steht nichts.
- `konsole.log` wird jetzt richtig gelesen (cp1252); vorher stand dort
  „f?r“ statt „für“.

**Gleiches Erbgut wird nicht zweimal gerechnet** (seit 13.11.2026): Die Elite
kommt unverändert in die nächste Generation. Ihr Ergebnis wird übernommen
(`ERGEBNIS.txt` mit `uebernommen_von = G02-K05`, Flagge FERTIG gleich beim
Export), statt Star-CCM+ noch einmal dasselbe rechnen zu lassen.
`Laufkonfiguration.wiederverwenden = False` schaltet das ab.

**Mehrere Rechnungen gleichzeitig** (HPC, mehrere Lizenzen):
`gleichzeitig: 12` und z. B. `kerne: 20` unter `starccm:`. Der Treiber baut
erst alle Geometrien einer Generation, dann rechnen bis zu `gleichzeitig`
Kandidaten parallel, jeder mit seiner eigenen Kopie der Basis-Sim im
Kandidatenordner. *Anhalten* beendet alle. Verlangen `gleichzeitig × kerne`
mehr Kerne, als der Rechner hat, kommt die Meldung vor dem Start —
überbuchte Kerne machen jede Rechnung um ein Vielfaches langsamer. Für 2D
bringen mehr als etwa 16–20 Kerne je Rechnung kaum noch etwas.

Dann:

```bash
python -m fse_aero.cli starccm <kandidatenordner>     # ein Fall, zum Testen
python -m fse_aero.cli studie                         # Fenster: "Wer bewertet: Star-CCM+"
python tools/schleife.py laeufe/v1 --cfd starccm      # dasselbe ohne Fenster
```

Ohne Lizenzdatei und mit `gleichzeitig: 1` laufen die Kandidaten strikt
nacheinander. Anhalten beendet Star-CCM+ sofort und gibt die Lizenz frei; der
unterbrochene Kandidat wird beim Fortsetzen neu gerechnet. Hängt eine
Rechnung länger als `zeitlimit_min`, wird sie abgebrochen und als Fehler
verbucht. Die Basis-Simulation wird nie gespeichert.

Das Makro lässt sich ohne Star-CCM+ prüfen (`python tools/pruefe_makro.py`,
gegen eine Nachbildung in `tools/makros/pruefung/`) und gegen die echte
Version in NetBeans — Anleitung „Star-CCM+-Makro einrichten und prüfen“.
Die alten Bash-Haken `tools/haken/cfd.sh` sind damit für Star-CCM+ nicht
mehr nötig.

### Zwei Fenster, zwei Fragen

Die Live-Ansicht ist der Zeichentisch für **eine** Anordnung: Regler
schieben, sofort sehen, was passiert.

```bash
python -m fse_aero.cli ansehen
```

Für eine Studie ist das das falsche Werkzeug — dort dreht kein Mensch an
Reglern, sondern ein Algorithmus innerhalb von Grenzen, und das über
Stunden. Dafür gibt es ein eigenes Fenster:

```bash
python -m fse_aero.cli studie --ordner laeufe/v1
```

Links der Verlauf und der beste Entwurf, rechts die Grenzen der Suche, das
Abbruchkriterium und der Stand. Bedient wird damit derselbe Lauf, den auch
`tools/schleife.py` fährt — dasselbe `lauf.json`, dieselben Flaggen. Das
Fenster ist eine Sichtscheibe, kein eigener Mechanismus: Man kann einen Lauf
hier starten, das Fenster zumachen, ihn auf dem Rechenknoten weiterfahren
und später wieder hineinschauen.

Wer bewertet, wird im Fenster gewählt:

| Wahl | wofür |
|---|---|
| auf die Simulation warten | Das Programm baut die STEP und legt sie im Kandidatenordner ab. Die Simulation läuft anderswo und hinterlegt dort `ERGEBNIS.txt` und die Flagge `FERTIG`. |
| Programm aufrufen | Dasselbe, nur startet das Programm die Simulation selbst — ein Aufruf je Kandidat, Kandidatenordner als letztes Argument. |

Die Geometrie baut das Programm in beiden Fällen selbst (OpenCascade,
direkt aus den Punktdateien). Das Panelverfahren und der Weg über ein
fremdes CAD stehen nicht mehr im Fenster: Das eine rechnet reibungsfrei und
taugt nicht als Grundlage einer Studie, das andere wird dafür nicht
gebraucht. Beide gibt es weiterhin auf der Kommandozeile —
`tools/schleife.py --cfd panel --cad <befehl>` — als Platzhalter für
Probeläufe und Zahlenproben.

**Die Grenzen sind weit gesetzt.** Sehne 60–900 mm, Anstellwinkel −10°…+60°,
Flaps 10–110 % vom Hauptelement (seit 19.11.2026; 18.11.: 100 %), Slats 10–50 %, jedes Element mindestens 60 mm Sehne (seit 19.11. nachts; vorher 40 mm), Slot Gap 0,3–15 % der Sehne. Das
kostet ein paar vergebliche Kandidaten — bei drei Elementen sind rund 16 %
der zufälligen Entwürfe nicht baubar —, aber der Geometriefilter fängt die
in Millisekunden ab, bevor eine Rechnung startet. Für einen gezielten
Nachlauf um einen gefundenen Entwurf herum setzt man sie eng:

Höhenvergleich (19.11.2026): `tools/dd_hoehen.py` rechnet die besten Kandidaten eines fertigen DD-Laufs noch einmal mit dem tiefsten Punkt auf anderen Höhen (Standard 30 und 50 mm statt 45 mm) und schreibt `04_Hoehenvergleich/Hoehenvergleich.txt`. Unter Windows: `Schritt8_Hoehen_nachrechnen.bat`.

```bash
python -m fse_aero.cli schleife start --ordner laeufe/fein \
       --sehne-min 280 --sehne-max 340 --winkel-min 0 --winkel-max 20
```

**Dunkel oder hell.** Beide Fenster teilen sich eine Farbpalette
(`fse_aero/anzeige.py`). Umgestellt wird sie an einer Stelle:

```yaml
ansicht:
  thema: dunkel        # oder hell
```

Die Diagramme im Abschlussordner (`verlauf.png`, `bestenliste.png`) bleiben
bewusst hell — die landen in Berichten und auf Papier.

**Rein auf der Simulation.** Das Panelverfahren sortiert nicht mehr vor: Es
kann Abtrieb und Druck schätzen, aber weder Widerstand noch Ablösung, und
darf deshalb keinen Entwurf verwerfen, den die Simulation nie zu sehen
bekommt. Aus demselben Grund zeigt die Live-Ansicht keine Umströmung mehr
und keinen Bauraum — der ist eine Regelwerksfrage, die am Fahrzeug
entschieden wird, nicht am Zeichentisch. Geprüft wird dort weiterhin, ob
sich Elemente durchdringen oder ein Spalt zu eng zum Fertigen ist.

### Der Bauraum

Vorgabe Aero (November 2026), alle Höhen über der Straße:

| Grenze | Wert | Einstellung |
|---|---|---|
| Länge des ganzen Flügels (Slat eingeschlossen) | höchstens 580 mm | `bauraum.tiefe_mm` |
| tiefster Punkt | mindestens 30 mm | `bauraum.bodenabstand_mm` |
| höchster Punkt | höchstens 350 mm | `bauraum.oberkante_mm` |

Gerechnet wird mit dem tiefsten Punkt auf `simulation.bodenabstand_mm`:
**45 mm = 30 mm Mindesthöhe + 15 mm Sicherheit** für alles, was den Flügel
im Fahrbetrieb näher an die Straße bringt (Nicken beim Bremsen, Wanken in
der Kurve, Sturz, Reifeneinfederung, Durchbiegung). Die 15 mm sind eine
Schätzung, bis die Federwegsmessung Zahlen liefert. Nach oben bleiben dem
Flügel 350 − 45 = 305 mm. Ein Bodenabstand unter 30 mm wird beim
Anlegen eines Laufs abgelehnt. Im Studienfenster stehen alle vier Werte
unter *Aufbau* und *Bauraum*.

Die 580 mm: Das Regelwerk erlaubt 700 mm vor der Vorderkante des
Vorderreifens, davon gehen 75 mm Freigang ab (T 2.1.3) — bleiben 625 mm.
Seit dem T 2.1.4-Quader steht die Endplatte direkt vor dem Reifen, und sie
darf vorn und hinten etwas über die Profile hinausragen. T 2.1.3 wird nur bei
Geradeausstellung der Lenkung gemessen; beim Einlenken ist nur die
Freigängigkeit zwischen Reifen und Flügel zu prüfen, eine Regelreserve
braucht es dafür nicht. Die 2D-Studie gilt für den mittleren Bereich zwischen den
Reifen; der Bereich vor dem Reifen und die Endplatte bekommen ein eigenes
Konzept (3D). Die Studie rechnet die Profile mit 580 mm (Entscheidung
Marco, 18.11.2026; kurz davor 550 mm).

**Wie der Flügel auf die Höhe kommt.** Die STEP hat die Nase des
Hauptelements im Ursprung. Der tiefste Punkt liegt beim kopfüber
eingebauten, gewölbten Profil aber nicht an der Nase, sondern je nach Form
10 bis 60 mm darunter. Deshalb rechnet das Werkzeug für jeden Kandidaten aus,
wie hoch die Nase stehen muss, damit der tiefste Punkt genau auf
`bodenabstand_mm` liegt, und schreibt es in die Übersicht:

```
bodenabstand_mm = 45.0000
nase_ueber_strasse_mm = 78.8025
```

Das Star-CCM+-Makro setzt diesen Wert in die Verschiebung „Translate“ der
Operation „Transform“ der Basis-Simulation und misst nach dem Vernetzen
nach, ob der tiefste Punkt wirklich auf 45 mm liegt (sonst Abbruch statt
falscher Zahlen). So rechnen alle Kandidaten mit demselben Bodenabstand —
eine feste Nasenhöhe würde Formen bevorzugen, die nur deshalb besser
abschneiden, weil sie näher an die Straße reichen. Auch der Abgleich prüft
`nase_ueber_strasse_mm` gegen die Geometrie nach.

Entwürfe, die nicht hineinpassen, rechnet die Studie nicht: Schon beim
Erzeugen einer Generation wird ein solcher Entwurf durch einen neuen
ersetzt („nachgezogen“, bis zu 100 Versuche), damit kein Platz der
Generation verschenkt wird. Bei drei Elementen trifft das ohne diese
Regel gut drei Viertel der Zufallsentwürfe. `herkunft.txt` vermerkt, wie
viele Entwürfe vorher verworfen wurden. Abschaltbar mit `--ohne-bauraum`.

### Woher ein Entwurf kommt

Jeder Kandidat trägt eine Kennung nach dem Muster **`G03-K07`** — Generation 3,
Kandidat 7. Kurz genug für eine Diagrammbeschriftung, eindeutig über den
ganzen Lauf, sortierbar.

Die Ordner liegen flach je Generation, nicht verschachtelt unter ihren
Eltern. Das ist Absicht: Ein Kind hat zwei Eltern, die Elite hat einen, und
derselbe Entwurf kann in mehreren Zweigen weiterleben — das ist ein Netz,
kein Baum, und als Ordnerstruktur wäre es nicht abbildbar. Die Abstammung
steht deshalb *in* den Ordnern, nicht in ihrer Verschachtelung:

```
gen_003/kandidat_07/herkunft.txt
```

```
  Kennung      G03-K07
  entstanden   Kreuzung zweier Eltern

  Eltern
    G02-K04   Guete    1.7191
    G02-K08   Guete    1.4891

  Danach veraendert (Mutation), 2 Gen(e):
    Flap 1         Anstellwinkel        12.000 ->    16.420  Grad
    Hauptelement   Profildicke           0.100 ->     0.213

  Was diesen Entwurf ausmacht
  (groesste Unterschiede zum ersten Elternteil):
    Flap 1         Anstellwinkel        12.000 ->    16.420  Grad  (6 % der Spanne)
```

Dazu im Laufordner eine Tabelle über alle Kandidaten — `stammbaum.csv`,
direkt in Excel zu öffnen:

```
kennung  generation  kandidat  art       eltern           guete     status
G02-K03  2           3         kreuzung  G01-K07+G01-K01  1.481200  fertig
G02-K04  2           4         kreuzung  G01-K01+G01-K08  1.719100  fertig
G02-K05  2           5         kopie     G01-K01          1.648600  fertig
```

### Die Zielgröße darf eine Formel sein

Die Simulation schreibt **rohe Zahlen** in `ERGEBNIS.txt` — Abtrieb,
Widerstand, Moment. Gewichtet wird erst hier:

```yaml
zielgroesse: abtrieb                           # eine Größe
zielgroesse: abtrieb / widerstand              # Effizienz
zielgroesse: abtrieb - 1.5 * widerstand        # Abtrieb mit Strafe
zielgroesse: abtrieb - max(0, widerstand - 0.6) * 10   # weiche Grenze
```

Das ist der Grund, die Gewichtung *nicht* schon in der Simulation
auszurechnen: Steht in `ERGEBNIS.txt` nur noch ein Verhältnis, sind die
Einzelwerte weg, und jede Änderung an der Gewichtung kostet 960 neue
Rechnungen. So kostet sie eine Zeile.

Erlaubt sind die Schlüssel aus `ERGEBNIS.txt`, Zahlen, `+ - * / **`,
Klammern und `abs/min/max` — ausgewertet über den Syntaxbaum mit
Positivliste, nicht per `eval`.

### Harte Grenzen

Eine Strafe in der Zielformel ist ein **Handel**: „Die Grenze darf ich
reißen, wenn ich genug Abtrieb dafür bekomme." Und genau diesen Handel
nimmt der Algorithmus auch an. Eine Nebenbedingung ist kein Handel:

```bash
--nebenbedingung "widerstand < 0.7" --nebenbedingung "cf_min > 0.001"
```

Wer eine davon reißt, landet **grundsätzlich hinter jedem**, der alle
einhält — egal wie gut seine Güte ist. Unter den Verletzern gewinnt der mit
dem kleinsten Verstoß, damit eine Population, in der anfangs niemand die
Grenzen hält, trotzdem eine Richtung hat (Rangfolge nach Deb).

Nachgemessen an einer Vorschrift, bei der mehr Abtrieb zwangsläufig mehr
Widerstand kostet:

| | Abtrieb | Widerstand |
|---|---:|---:|
| ohne Bedingung | 2,060 | 0,849 |
| `widerstand < 0.7` | 1,870 | **0,699** |

Ein Verletzer gilt nicht als *gescheitert* — seine Zahlen sind gültig und er
bleibt im Wettbewerb, er steht nur hinten. `stammbaum.csv` führt dafür zwei
eigene Spalten, und der Abschlussbericht markiert unzulässige Entwürfe auf
der Bestenliste.

### Anstellwinkel-Sweep

Vorgabe Phi (13./14.11.2026): Jede **Variante** (ein Kandidat, also eine
Profilkombination) wird bei mehreren Anstellwinkeln gerechnet, jede davon
ist eine **Konfiguration**. Alle Konfigurationen einer Variante laufen in
**einer** Star-CCM+-Rechnung, jede in einer eigenen Region – so skaliert
die Rechnung auf viele Kerne. Bewertet und verglichen wird die Variante mit
ihrer **repräsentativen** Konfiguration – ohne Ziel-Abtrieb der mit dem
höchsten Abtrieb, mit Ziel-Abtrieb nach Phis Regel (siehe unten).

```bash
--sweep -2 -1 -0.5 0 0.5 1 2          # oder im Studienfenster: ANSTELLWINKEL-SWEEP
```

- Das Werkzeug platziert die Variante wie immer (0 Grad, Flapwinkel sind
  Teil des Erbguts). Gedreht wird **in Star-CCM+**, der ganze Aufbau um die
  **Nase (Leading Edge) des Hauptelements**, positiv = mehr Wirkung (beim
  Abtriebsflügel Hinterkante hoch). 0 Grad muss dabei sein.
- Die Übersicht sagt dem Makro je Winkel: `sweep_winkel_grad`,
  `sweep_drehung_z_grad` (Drehung um +z), `sweep_nase_mm` (Nasenhöhe danach)
  und `sweep_tiefster_mm` (wo der tiefste Punkt dann liegen muss – das Makro
  misst nach). `sweep_hoehe`: `nase` (Vorgabe, Entscheidung Marco 15.11.:
  reine Drehung um die Nase – die Nase bleibt, der tiefste Punkt wandert um
  wenige Millimeter) oder `tiefster_punkt` (tiefster Punkt bei jedem Winkel
  wieder auf dem Bodenabstand).
- **Makro:** 0 Grad rechnet die Master-Kette, jeder weitere Winkel eine
  **Kette** der Basis-Sim wie `AOA_1` – `Transform_AOA_k` (neue Teile
  erzeugen), `Subtract_AOA_k`, eine Vernetzung mit Regel „Airfoil“, Region
  `Fluid_AOA_k`, Reports `Cl_AOA_k`, `Cd_AOA_k`, `Cp Min_AOA_k`, Plots
  `Cl_AOA_k Monitor Plot` … Das Makro stellt Drehung und Höhe ein, hängt
  genau die gedrehten Profilkopien in `Subtract_AOA_k`, ordnet Rand und
  Netzregel zu, misst die Höhe nach und schreibt je Konfiguration
  `konfig_<i>_…` in die ERGEBNIS.txt. Fehlen Ketten, nennt es alle auf
  einmal. Ein Winkel, der scheitert, kostet nicht die ganze Variante.
- **Werkzeug:** wählt die repräsentative Konfiguration, schreibt
  `sweep.csv` (eine Zeile je Winkel) und setzt `abtrieb`, `widerstand`,
  Streuung, Rückströmung … des Kandidaten auf ihre Werte, dazu
  `repraesentant_winkel_grad`, `sweep_abtrieb_min/max`, `sweep_gelungen`.
  Scheitern alle Winkel, ist der Kandidat gescheitert.
- Zielgröße und Nebenbedingungen gelten für die repräsentative
  Konfiguration.
- **Phis Regel (seit 16.11.2026, `fse_aero/winkel.py`):** Feld
  „Ziel-Abtrieb“ im Studienfenster (`sweep_ziel_abtrieb`). Unter den Winkeln,
  die das Ziel erreichen, zählt der mit dem **kleinsten Widerstand** –
  zwischen zwei Winkeln geradlinig interpoliert. Fällt der Abtrieb oberhalb
  eines Winkels wieder ab (Ablösung), ist nur nutzbar, was mindestens
  1,5 Grad darunter liegt; unruhige Winkel zählen nicht. Erreicht kein Winkel
  das Ziel, ist die Variante unzulässig (Verstoß = Abstand zum Ziel / Ziel).
  Dazu Zielgröße `widerstand`, Richtung `minimieren`. Neu in ERGEBNIS.txt:
  `repraesentant_interpoliert`, `sweep_abtrieb_nutzbar`, `sweep_zielverstoss`,
  `sweep_hinweise` (u. a. Randwarnung). Neben `sweep.csv` liegt
  `AOA_results.csv` (candidate_id, aoa_deg, C_D, C_L, status; C_L negativ =
  Abtrieb).

Offen (Termin mit Phi): Wie die Ketten entstehen – von Hand in der
Basis-Sim oder per Makro kopiert aus der Master-Kette (dann haben alle
Winkel sicher dasselbe Netz). Bis dahin müssen alle Ketten von Hand
dieselben Netzeinstellungen wie die Master-Kette bekommen.

### Wann ein Lauf aufhört — und was dann dasteht

Ein Lauf endet aus zwei Gründen. Entweder ist sein Kontingent aufgebraucht
(`--generationen`), oder er kommt nicht mehr voran: Hat sich der Beste über
zehn Generationen um weniger als 0,5 % verbessert, hört er von selbst auf
und schreibt den Grund dazu.

```bash
--stillstand 10              # Fenster in Generationen, 0 schaltet es ab
--stillstand-schwelle 0.005  # was als Verbesserung zählt
```

Dazu kommt ein optionaler dritter Grund: `--zielwert 2.4` hört auf, sobald
die Zielgröße den Wert erreicht. Ohne Angabe gibt es keinen — und das ist
der Normalfall. Einen Zielwert kennt man selten vorher: zu hoch gesetzt
hält er nie an, zu niedrig hält er an, bevor es interessant wird. Sinnvoll
ist er, wenn der Wert von außen vorgegeben ist („der Vorjahresflügel hatte
2,4 — alles darüber reicht uns").

Das ist keine Schönheitsfrage. Auf dem Rechenknoten kostet eine Generation
eine Reihe CFD-Rechnungen; zwanzig Generationen weiterzurechnen, in denen
sich nichts mehr bewegt, nimmt anderen die Warteschlange weg.

Am Ende entsteht `<lauf>/abschluss/`:

```
bericht.txt        was gelaufen ist, im Klartext
abschluss.json     dasselbe zum Weiterrechnen
verlauf.png        ob der Lauf konvergiert ist
bestenliste.png    die besten Entwürfe untereinander
platz_1 … platz_5  jeder davon fertig exportiert — Punktdateien
                   fürs Makro und die STEP
```

Auf der Bestenliste stehen keine fünf Varianten desselben Entwurfs: Wer sich
im Erbgut um weniger als 2 % der Gesamtspanne unterscheidet, gilt als
derselbe, und davon bleibt nur der bessere stehen. Der Bericht lässt sich
jederzeit auch mitten im Lauf schreiben:

```bash
python -m fse_aero.cli schleife bericht --ordner laeufe/v1
```

### Der Abgleich

Kommt die STEP aus dem CAD zurück, wird sie **nachgemessen** statt
angeschaut:

```bash
python -m fse_aero.cli abgleich <Kandidatenordner>
```

Das legt einen Schnitt durch die STEP und vergleicht ihn Punkt für Punkt mit
den Dateien, die hineingegangen sind — Kontur, Sehne, Nasenlage und vor allem
die Spalte. Letztere sind die Fangfrage: Wird im Makro versetzt, bevor
skaliert wird, stimmt jede Form und jede Sehne, aber alle Slot Gaps sind um
denselben Faktor daneben. Mit bloßem Auge ist das im CAD nicht zu sehen.

In der Optimierungsschleife läuft der Abgleich automatisch, und zwar **vor**
der Simulation — eine falsch aufgebaute Geometrie kostet damit Sekunden
statt Stunden Rechenzeit.

### Live-Ansicht mit Reglern

```bash
python -m fse_aero.cli ansehen
```

Öffnet ein Fenster mit einem Regler je Parameter. Beim Verschieben werden
Kontur, Skelettlinie, Krümmungsverlauf und alle Kennwerte sofort neu
berechnet. Damit lässt sich zeigen, was jeder einzelne Parameter geometrisch
bewirkt — nützlich für die Facharbeit und zum Erklären im Team.

**Eingezeichnet sind:** Sehnenlinie, größte Dicke, Nasenkreis und die
Anströmrichtung mit waagerechter Bezugslinie. Fährt man mit der Maus darüber,
erscheinen die Werte **in Millimetern und Grad**; ein Klick hält die Anzeige
fest, ein weiterer Klick löst sie wieder. Auch Skelettlinie und Hinterkante
sind so abfragbar.

Damit Millimeter überhaupt möglich sind, gibt es oben das Feld
**Sehnenlänge** (Voreinstellung 300 mm, änderbar in der Konfigdatei unter
`ansicht.sehnenlaenge_mm`). Alle Längen beziehen sich darauf. Der Regler
**Anstellwinkel** dreht das Profil gegen die Anströmung; der Winkel zwischen
der gepunkteten Bezugslinie und der Sehnenlinie ist genau dieser Wert.

Der **Nasenradius** wird aus der Kontur ermittelt. Nahe der Nase verhält sich
die Halbdicke wie a·√x, woraus der Krümmungsradius r = a²/2 folgt. Bei
NACA-Profilen trifft das den Sollwert 1,1019·t² auf zwei Nachkommastellen
genau. Bei Dateien mit sehr grober Punktverteilung an der Nase fällt der Wert
zu klein aus — dann gibt die hinterlegte Kontur den Radius schlicht nicht her.

Im Fenster:
- **Profil laden** — ein bekanntes Profil aus der Datenbank als Startpunkt
- **Einblendungen** — die vier Bemaßungen einzeln an- und abschalten
- **Aktive Formparameter** — auf weniger Parameter reduzieren; die Form mit
  allen Parametern bleibt gestrichelt sichtbar, sodass man direkt sieht,
  welches Formmerkmal verloren geht
- **Speichern** — den aktuellen Stand als `.dat` für XFOIL, XFLR5 oder CAD
- Die Kennwerte melden auch, wenn eine Einstellung geometrisch unbrauchbar
  wird (etwa wenn sich Ober- und Unterseite überschneiden)

Voraussetzung ist tkinter. Unter Windows und macOS ist das bei Python
standardmäßig dabei; unter Linux gegebenenfalls `sudo apt install python3-tk`.

Zu den Reglerbereichen: Sie decken den **vollen** Wertebereich der Datenbank ab,
nicht nur die 2-/98-Prozent-Grenzen. Sonst würden beim Laden extremer Profile
einzelne Werte stillschweigend beschnitten und die Form verfälscht — beim
AH 81-131 verschwand dadurch der S-Schlag. Für das zufällige Erzeugen von
Profilen gelten weiterhin die engeren Perzentilgrenzen, damit der Suchraum
frei von Ausreißern bleibt.

Neue Profile erzeugen und als `.dat` speichern (lesbar für XFOIL, XFLR5, CAD):

```bash
python -m fse_aero.cli erzeugen --anzahl 20 --name testprofil
python -m fse_aero.cli erzeugen --parameter 0.5 -0.2 0.1 --name mein_profil
```

Werden alle 13 Werte angegeben, ist der letzte die Hinterkantendicke:

```bash
python -m fse_aero.cli erzeugen --parameter 0.1 -0.05 0 0 0 0 0 0 0 0 0 0 0.015
```

**Alle Einstellungen stehen in `config/default.yaml`.** Dort wird geändert,
nicht im Programmcode. Die Datei ist vollständig kommentiert.

## Rechnen auf dem HPC (seit 20.11.2026)

Das Werkzeug und Phis Framework bleiben auf dem Windows-Rechner; nur der
Star-CCM+-Schritt je Kandidat geht auf den HPC der Uni (masternode, Slurm).
Ablauf je Kandidat (`fse_aero/hpc.py`): Kandidatenordner per `scp` hin,
`sbatch`, warten (`squeue`), nur Ergebnisse und Bilder zurück (keine `.sim`),
Ordner auf dem HPC löschen. Basis-Sim und Makro liegen je Inhalt einmal in
`~/fse_ml/_basis` bzw. `~/fse_ml/_makro`.

- Einmal einrichten: `python tools/hpc_einrichten.py` (bzw. `HPC_einrichten.bat`
  in `04_Testlauf_ML`): Benutzername, SSH-Schlüssel (Anmeldung ohne Passwort),
  Slurm, Platz, Pfad zu Star-CCM+, Testfall, Umschalten.
- Umschalten: `config/default.yaml` → `starccm: ausfuehrung: hpc` bzw. `lokal`.
  Einstellungen im Abschnitt `hpc:`.
- Der Lizenzschlüssel steht nie im Jobskript: er geht per ssh in `.podkey`,
  den der Job sofort liest und löscht; `star.log` wird auf dem HPC geschwärzt.
- Prüfung gegen eine Attrappe: `python tools/pruefe_hpc.py`.

## Was wo liegt

```
fse-aero/
├── config/default.yaml     ← hier stellst du alles ein
├── data/raw/               ← die Profil-Rohdaten (.dat), 2174 Dateien
├── data/processed/         ← erzeugt: Datensatz und gelerntes Modell
├── outputs/                ← erzeugt: Diagramme und neue Profile
└── fse_aero/               ← der Programmcode
    ├── io_dat.py           Einlesen/Schreiben der .dat-Dateien
    ├── geometry.py         Normalisieren, Neuabtasten, Prüfen
    ├── dataset.py          Aufbau des Datensatzes
    ├── parametrization.py  die Profil-DNA (PCA) und Parameter 13
    ├── wing.py             Mehrelement-Anordnung in Millimetern
    ├── aero.py             Panelverfahren (reibungsfreie Umströmung)
    ├── export.py           die STEP der Anordnung fürs CAD
    ├── solidworks.py       Punkt- und Parameterdateien fürs CAD-Modell
    ├── abgleich.py         misst die STEP aus dem CAD gegen die Vorgabe
    ├── kern.py             STEP direkt aus Python, ohne CAD dazwischen
    ├── optimize.py         genetischer Algorithmus
    ├── schleife.py         Optimierungslauf mit externer Bewertung
    ├── treiber.py          die Kette: CAD, Abgleich, Bewertung, Flagge
    ├── starccm.py          Star-CCM+ je Kandidat starten, Zeitlimit, Anhalten
    ├── plots.py            Diagramme
    ├── viewer.py           Live-Ansicht mit Reglern (eine Anordnung)
    ├── studie.py           Studienfenster (viele Anordnungen)
    ├── anzeige.py          die Farben beider Fenster, dunkel und hell
    ├── config.py           Konfiguration
    └── cli.py              Kommandozeile

tools/
├── makros/FseFall.java      das Star-CCM+-Makro (ein Kandidat: STEP -> ERGEBNIS.txt)
├── makros/pruefung/         Nachbildung von Star-CCM+ zum Pruefen - NICHT in NetBeans
├── makros/FSE_Fluegel.swb   das SolidWorks-Makro
├── haken/cad.sh             Aufruf von SolidWorks
├── haken/cad_python.sh      dieselbe Aufgabe ohne CAD
├── haken/cfd.sh             alter Aufruf von Star-CCM+ (ersetzt durch --cfd starccm)
├── schleife.sh              Treiber für die Schleife (Bash, Rechenknoten)
├── schleife.py              derselbe Treiber in Python, läuft überall
└── pruefe_*.py              die Zahlenproben
```

## Die Diagramme in `outputs/`

| Datei | Frage, die es beantwortet |
|---|---|
| `01_genauigkeit_vs_parameterzahl.png` | Wie viele Parameter brauche ich? |
| `02_grundformen.png` | Was bewirkt jeder Parameter geometrisch? |
| `03_rekonstruktion.png` | Werden bekannte Profile korrekt getroffen? |
| `04_fehlerverteilung.png` | Wie gut passt es über die ganze Datenbank? |
| `05_erzeugte_profile.png` | Entstehen aus Zufallszahlen brauchbare Profile? |
| `06_kruemmung.png` | Sind die Konturen wirklich glatt (Krümmungsverlauf)? |
| `aussortierte_profile.txt` | Welche Dateien wurden verworfen und warum? |

## Stetigkeit und Glattheit der Profile

Ein Profil kann auf drei Stufen „stetig" sein: die Kontur hat keine Sprünge
(C0), keine Knicke (C1), und einen stufenlosen Krümmungsverlauf (C2). Für die
Aerodynamik zählt vor allem die dritte Stufe, weil der Druckverlauf eng mit
der Krümmung zusammenhängt — eine wellige Krümmung erzeugt Störungen im
Druckverlauf und kann einen frühen Umschlag oder eine Ablösung auslösen.

Gemessen als Anzahl der Vorzeichenwechsel der Krümmung auf der Oberseite
(0–2 = sauber):

| | Anteil glatt (≤ 2 Wechsel) | schlechtester Wert |
|---|---|---|
| Originale aus der Datenbank | 68,4 % | 24 |
| daraus mit 12 Formparametern rekonstruiert | 79,5 % | 12 |
| neu erzeugte Profile | 78,3 % | 8 |

Die Parametrisierung wirkt also als **Rauschfilter**: Sie ist glatter als die
Rohdaten, weil Digitalisierungsrauschen einzelner Dateien nicht zu den
gelernten Grundformen passt und dabei herausfällt. Beispiel FX 63-145 —
24 Vorzeichenwechsel im Original, 2 nach der Rekonstruktion.

Rund ein Viertel der erzeugten Profile zeigt dennoch leichte Restwelligkeit,
die aus der Datenbank stammt. Für Stufe 2 ist deshalb ein zusätzlicher
Glättungsschritt vor der Strömungsberechnung vorgesehen.

---

## Datenherkunft

Die Profile stammen aus der **UIUC Airfoil Coordinate Database**
(University of Illinois, m-selig.ae.illinois.edu). Sie liegen hier bereits
vereinheitlicht im Ordner `data/raw/`.

Eigene Profile lassen sich einfach ergänzen: `.dat`-Datei in `data/raw/`
legen und `aufbereiten` erneut ausführen. Beide gängigen Dateiformate
(Selig und Lednicer) werden automatisch erkannt.

## Qualitätssicherung

Die geometrische Aufbereitung wurde gegen bekannte Sollwerte geprüft:

| Profil | Dicke gerechnet | Sollwert | Wölbung gerechnet | Sollwert |
|---|---|---|---|---|
| NACA 0012 | 11,99 % | 12 % | 0,00 % | 0 % |
| NACA 2412 | 12,01 % | 12 % | 1,92 % | 2 % |
| NACA 4412 | 12,02 % | 12 % | 3,92 % | 4 % |
| NACA 23012 | 12,01 % | 12 % | 1,84 % | 1,8 % |

Von 2174 Dateien wurden 2168 übernommen. Die 6 aussortierten sind
Sonderprofile mit 47–80 % Dicke (Windkraft-Wurzelprofile, NACA 0050–0080),
die für einen Flügel ohnehin nicht in Frage kommen.

Dazu kommen 290 Zahlenproben. Ein Befehl rechnet alles nach:

```bash
python tools/pruefe_alles.py
```

Das dauert rund zwei Minuten und endet mit einer einzigen Zeile. Es prüft
vorher, ob Python und die Pakete stimmen und ob die Profil-DNA gelernt ist —
wer das Programm übernimmt, soll nicht erst raten müssen, woran es liegt.

**Unter Windows** wird nur der Teil übersprungen, der `tools/schleife.sh`
fährt — ein Bash-Skript. Die Kette selbst wird trotzdem geprüft, über den
Python-Treiber (siehe unten). Auf dem Rechenknoten läuft beides.

Einzeln geht auch:

```bash
python tools/pruefe_aero.py          # 19 Prüfungen: Panelverfahren
python tools/pruefe_export.py        # 15 Prüfungen: die STEP
python tools/pruefe_optimierung.py   # 26 Prüfungen: genetischer Algorithmus
python tools/pruefe_kern.py          # 20 Prüfungen: STEP aus Python
python tools/pruefe_abgleich.py      # 39 Prüfungen: CAD gegen Skript
python tools/pruefe_abschluss.py     # 100 Prüfungen: Ziel, Grenzen, Abbruch
python tools/pruefe_studie.py        # 41 Prüfungen: Treiber, Fenster, Farben
python tools/pruefe_kette.py         # 30 Prüfungen: die ganze Kette
```

Die letzten beiden prüfen nicht nur den Gutfall: Sie bauen absichtlich
falsche CAD-Modelle — falsch skaliert, falsch gedreht, ein Element zu wenig,
eine Delle von 0,8 mm — und sehen nach, ob der Abgleich sie auch findet. Ein
Prüfprogramm, das nur zeigt, dass das Richtige funktioniert, beweist nichts
über den Fall, für den es gebaut wurde.

---

## Wie es weitergeht

Stand 11.11.2026: Das Werkzeug erzeugt, vermisst und verwaltet Kandidaten
vollständig; die Anbindung an Star-CCM+ 2606 ist geschrieben, gegen die
echte Version übersetzt und auf die leere Basis-Simulation des Teams
umgestellt (Nase im Ursprung, Höhe über `nase_ueber_strasse_mm`). Offen
sind der erste vollautomatische Fall mit der leeren Basis, der Vergleich
mit einer Rechnung von Hand in derselben Basis, eine Mini-Studie zur
Laufzeit je Fall und die Netzstudie. Der Bauraum steht seit 12.11.2026
(580 mm lang, 30 bis 350 mm über der Straße, gerechnet mit 45 mm
Bodenabstand); offen ist noch, ob 15 mm Sicherheit über der Mindesthöhe
reichen (Federwegsmessung). Danach die erste echte Studie, die besten Kandidaten
anschließend in die 3D-Validierung.
