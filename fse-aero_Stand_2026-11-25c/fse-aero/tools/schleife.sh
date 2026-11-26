#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# FSE Aero - Treiber fuer die Optimierungsschleife
#
# Die Kette:
#
#     Python  ->  Punktdateien  ->  SolidWorks  ->  STEP  ->  Star-CCM+
#        ^                                                        |
#        +----------------  ERGEBNIS.txt  <-----------------------+
#
# Dieses Skript haelt die Kette am Laufen. Es rechnet selbst nichts - es
# wartet auf Flaggen, ruft die beiden Haken auf und schiebt den Algorithmus
# eine Generation weiter.
#
# Die beiden Haken liegen daneben und gehoeren euch:
#
#     haken/cad.sh    bekommt einen Kandidatenordner, baut daraus im CAD
#                     die Geometrie und legt geometrie.step dort ab.
#                     Alternative ohne CAD: haken/cad_python.sh, umgeschaltet
#                     mit HAKEN_CAD=cad_python.sh
#     haken/cfd.sh    bekommt denselben Ordner, rechnet die Simulation und
#                     legt ERGEBNIS.txt dort ab
#
# Zwischen beiden sitzt der Abgleich: Er misst die STEP, die aus dem CAD
# kommt, gegen die Punktdateien nach, die hineingegangen sind. Faellt ein
# Kandidat durch, wird er als gescheitert vermerkt und gar nicht erst
# simuliert. Abschalten mit ABGLEICH=0.
#
# Das Skript setzt die Flagge FERTIG selbst, erst nachdem cfd.sh
# zurueckgekommen ist und eine Ergebnisdatei hinterlassen hat. Damit kann
# Python nie eine Datei lesen, die gerade erst halb geschrieben wurde.
#
# Aufruf:
#     tools/schleife.sh <lauf-ordner> [zusaetzliche Argumente fuer "start"]
#
#     tools/schleife.sh laeufe/fluegel_v1 --elemente 1 --population 24
#
# Ein unterbrochener Lauf wird einfach mit demselben Aufruf fortgesetzt -
# der Zustand steht in lauf.json, nicht in diesem Skript.
#
# Nur warten, weil CAD und Simulation woanders laufen:
#     NUR_WARTEN=1 tools/schleife.sh laeufe/fluegel_v1
#
# Ohne Abgleich, oder mit weicherer Schranke:
#     ABGLEICH=0 tools/schleife.sh laeufe/fluegel_v1
#     ABGLEICH_TOLERANZ=0.5 tools/schleife.sh laeufe/fluegel_v1
# ---------------------------------------------------------------------------

set -euo pipefail

LAUF="${1:-outputs/schleife}"
shift || true

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WURZEL="$(dirname "$HIER")"
PYTHON="${PYTHON:-python}"
HAKEN="${HAKEN:-$HIER/haken}"
# Welcher CAD-Haken. cad.sh ruft SolidWorks, cad_python.sh baut die STEP
# selbst - fuer die zweidimensionale Rechnung reicht das und es laeuft
# auf jedem Rechner.
HAKEN_CAD="${HAKEN_CAD:-cad.sh}"
WARTE_SEKUNDEN="${WARTE_SEKUNDEN:-10}"
NUR_WARTEN="${NUR_WARTEN:-0}"
# Abgleich der STEP gegen die Vorgabe. ABGLEICH=0 schaltet ihn ab.
ABGLEICH="${ABGLEICH:-1}"
ABGLEICH_TOLERANZ="${ABGLEICH_TOLERANZ:-0.20}"
PROTOKOLL="$LAUF/schleife.log"

cd "$WURZEL"

melde() {
    local zeile="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "$zeile"
    mkdir -p "$LAUF"
    echo "$zeile" >> "$PROTOKOLL"
}

abbruch() {
    melde "ABBRUCH: $*"
    exit 1
}

# --- Start oder Fortsetzung ------------------------------------------------

if [[ -f "$LAUF/lauf.json" ]]; then
    melde "Lauf in $LAUF wird fortgesetzt."
else
    melde "Neuer Lauf in $LAUF."
    $PYTHON -m fse_aero.cli schleife start --ordner "$LAUF" "$@" \
        || abbruch "Der Lauf liess sich nicht anlegen."
fi

# --- Hauptschleife ---------------------------------------------------------

while true; do
    GEN=$(sed -n 's/.*"generation": *\([0-9]*\).*/\1/p' "$LAUF/lauf.json" | head -1)
    GENORDNER=$(printf "%s/gen_%03d" "$LAUF" "$GEN")
    melde "Generation $GEN - arbeite $GENORDNER ab."

    # -- Kandidaten abarbeiten ---------------------------------------------
    if [[ "$NUR_WARTEN" != "1" ]]; then
        for ORDNER in "$GENORDNER"/kandidat_*; do
            [[ -d "$ORDNER" ]] || continue
            # Nur was exportiert und noch nicht bewertet ist. Vom Vorfilter
            # aussortierte Kandidaten tragen bereits FERTIG.
            [[ -f "$ORDNER/BEREIT" ]] || continue
            [[ -f "$ORDNER/FERTIG" ]] && continue

            melde "  $(basename "$ORDNER"): CAD"
            if ! "$HAKEN/$HAKEN_CAD" "$ORDNER" >> "$PROTOKOLL" 2>&1; then
                melde "  $(basename "$ORDNER"): CAD fehlgeschlagen"
                printf 'status = fehler\ngrund = CAD fehlgeschlagen\n' \
                    > "$ORDNER/ERGEBNIS.txt"
                date -Iseconds > "$ORDNER/FERTIG"
                continue
            fi

            # -- Abgleich: hat das CAD gebaut, was das Skript wollte? -----
            # Bewusst VOR der Simulation. Eine falsch aufgebaute Geometrie
            # laesst sich hier in Sekunden erkennen; in der Simulation
            # kostet sie Stunden und liefert am Ende eine Zahl, die zu
            # keinem Entwurf gehoert.
            if [[ "$ABGLEICH" != "0" ]]; then
                melde "  $(basename "$ORDNER"): Abgleich"
                if ! $PYTHON -m fse_aero.cli abgleich "$ORDNER" \
                        --toleranz "$ABGLEICH_TOLERANZ" >> "$PROTOKOLL" 2>&1; then
                    GRUND=$(sed -n 's/^  - //p' "$ORDNER/abgleich.txt" 2>/dev/null \
                            | head -1)
                    melde "  $(basename "$ORDNER"): CAD weicht ab - ${GRUND:-siehe abgleich.txt}"
                    printf 'status = fehler\ngrund = CAD weicht von der Vorgabe ab: %s\n' \
                        "${GRUND:-siehe abgleich.txt}" > "$ORDNER/ERGEBNIS.txt"
                    date -Iseconds > "$ORDNER/FERTIG"
                    continue
                fi
            fi

            melde "  $(basename "$ORDNER"): Simulation"
            if ! "$HAKEN/cfd.sh" "$ORDNER" >> "$PROTOKOLL" 2>&1; then
                melde "  $(basename "$ORDNER"): Simulation fehlgeschlagen"
                printf 'status = fehler\ngrund = Simulation fehlgeschlagen\n' \
                    > "$ORDNER/ERGEBNIS.txt"
                date -Iseconds > "$ORDNER/FERTIG"
                continue
            fi

            if [[ ! -f "$ORDNER/ERGEBNIS.txt" ]]; then
                melde "  $(basename "$ORDNER"): keine Ergebnisdatei"
                printf 'status = fehler\ngrund = ERGEBNIS.txt fehlt\n' \
                    > "$ORDNER/ERGEBNIS.txt"
            fi
            # Die Flagge ganz zuletzt - das ist die ganze Absicherung.
            date -Iseconds > "$ORDNER/FERTIG"
            melde "  $(basename "$ORDNER"): fertig"
        done
    fi

    # -- Warten, bis alle Ergebnisse da sind -------------------------------
    while true; do
        OFFEN=0
        for ORDNER in "$GENORDNER"/kandidat_*; do
            [[ -d "$ORDNER" ]] || continue
            [[ -f "$ORDNER/FERTIG" ]] || OFFEN=$((OFFEN + 1))
        done
        [[ "$OFFEN" -eq 0 ]] && break
        melde "  warte auf $OFFEN Kandidaten ..."
        sleep "$WARTE_SEKUNDEN"
    done

    date -Iseconds > "$GENORDNER/ALLE_FERTIG"
    melde "Generation $GEN vollstaendig bewertet."

    # -- Naechste Generation erzeugen --------------------------------------
    AUSGABE=$($PYTHON -m fse_aero.cli schleife weiter --ordner "$LAUF" 2>&1) \
        || { echo "$AUSGABE" >> "$PROTOKOLL"; abbruch "Schritt 'weiter' fehlgeschlagen - siehe $PROTOKOLL"; }
    echo "$AUSGABE" >> "$PROTOKOLL"
    echo "$AUSGABE"

    if grep -q "Lauf abgeschlossen" <<< "$AUSGABE"; then
        melde "Fertig."
        break
    fi
done

melde "Endstand:"
$PYTHON -m fse_aero.cli schleife status --ordner "$LAUF" | tee -a "$PROTOKOLL"
