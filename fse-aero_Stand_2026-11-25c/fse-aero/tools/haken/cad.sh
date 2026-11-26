#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Haken 1: Punktdateien -> SolidWorks -> STEP
#
# Bekommt einen Kandidatenordner und soll darin geometrie.step hinterlassen.
# Im Ordner liegen:
#
#     profil.txt              Punktliste, zwei Spalten x und y, normiert
#                             auf Sehne 1, Nase im Ursprung
#     gen_NN_kandidat_MM.txt  Uebersicht: Sehne in mm, Drehung, Versatz -
#                             oben zum Anschauen, unten zum Einlesen
#
# Das Makro dazu liegt in tools/makros/FSE_Fluegel.swb; wie es eingerichtet
# wird, steht daneben in LIESMICH_MAKRO.txt. Es holt sich den Ordner aus der
# Umgebungsvariablen FSE_ORDNER - deshalb wird sie hier gesetzt.
#
# WICHTIG, steht auch in der LIESMICH: erst skalieren, dann drehen, dann
# versetzen. Andersherum schrumpfen die Slot Gaps mit der Skalierung mit.
# Ob das eingehalten wurde, prueft das Treiberskript gleich im Anschluss
# mit "fse-aero abgleich" nach - von Hand ist dieser Fehler nicht zu sehen.
#
# Einstellen laesst sich das ueber die Umgebung, damit hier nichts
# umgeschrieben werden muss:
#
#     SOLIDWORKS   Pfad zu SLDWORKS.exe
#     MAKRO        Pfad zur .swp-Datei, wahlweise mit Prozedur dahinter:
#                  C:\fse\makros\FSE_Fluegel.swp!Modul1.NeuAufbauen
#     FSE_VORLAGE  Grundmodell fuer die Betriebsart "Aktualisieren"
#     ZEITGRENZE   Sekunden, bevor abgebrochen wird (Vorgabe 600)
#
# Rueckgabewert 0 heisst erfolgreich, alles andere gilt als Fehlschlag und
# der Kandidat wird als gescheitert vermerkt.
# ---------------------------------------------------------------------------
set -euo pipefail
ORDNER="${1:?Kandidatenordner fehlt}"

echo "[cad] $ORDNER"
ls "$ORDNER"/profil*.txt >/dev/null || { echo "[cad] keine Punktdatei"; exit 1; }
grep -lq anzahl_elemente "$ORDNER"/*.txt 2>/dev/null \
    || { echo "[cad] keine Uebersichtsdatei im Ordner"; exit 1; }

SOLIDWORKS="${SOLIDWORKS:-}"
MAKRO="${MAKRO:-}"
ZEITGRENZE="${ZEITGRENZE:-600}"

if [[ -z "$SOLIDWORKS" || -z "$MAKRO" ]]; then
    echo "[cad] PLATZHALTER - SOLIDWORKS und MAKRO sind nicht gesetzt."
    echo "[cad] Beispiel:"
    echo "[cad]   export SOLIDWORKS='/mnt/c/Program Files/SOLIDWORKS Corp/SOLIDWORKS/SLDWORKS.exe'"
    echo "[cad]   export MAKRO='C:\\fse\\makros\\FSE_Fluegel.swp'"
    exit 1
fi

# Das Makro erwartet einen Windows-Pfad. Unter WSL wird umgerechnet, sonst
# bleibt der Pfad, wie er ist.
if command -v wslpath >/dev/null 2>&1; then
    FSE_ORDNER="$(wslpath -w "$ORDNER")"
else
    FSE_ORDNER="$ORDNER"
fi
export FSE_ORDNER
export FSE_VORLAGE="${FSE_VORLAGE:-}"
echo "[cad] FSE_ORDNER=$FSE_ORDNER"

# Eine alte STEP muss weg, bevor es losgeht. Sonst gilt am Ende die Datei
# des vorigen Kandidaten als Ergebnis dieses Laufs - ein Fehler, der sich
# nur dadurch bemerkbar macht, dass zwei Kandidaten dieselbe Zahl liefern.
rm -f "$ORDNER/geometrie.step" "$ORDNER/makro_log.txt"

timeout "$ZEITGRENZE" "$SOLIDWORKS" /m "$MAKRO" || {
    echo "[cad] SolidWorks kam nicht durch (Zeitgrenze ${ZEITGRENZE}s oder Fehler)"
    [[ -f "$ORDNER/makro_log.txt" ]] && tail -5 "$ORDNER/makro_log.txt"
    exit 1
}

if [[ ! -f "$ORDNER/geometrie.step" ]]; then
    echo "[cad] das Makro hat keine geometrie.step hinterlassen"
    [[ -f "$ORDNER/makro_log.txt" ]] && tail -10 "$ORDNER/makro_log.txt"
    exit 1
fi

echo "[cad] geometrie.step liegt bereit ($(wc -c < "$ORDNER/geometrie.step") Byte)"
