// Simcenter STAR-CCM+ macro: FseFall.java
// ===========================================================================
//  FSE Aero - ein Kandidat der Fluegelstudie, von der STEP bis zur Zahl
//
//  Was dieses Makro tut
//  --------------------
//  Star-CCM+ wird fuer jeden Kandidaten einmal ohne Oberflaeche gestartet:
//
//      starccm+ -batch FseFall.java -np 6 basis.sim
//
//  basis.sim ist die LEERE Basis-Simulation des Teams (seit 11.11.2026,
//  "2D_Sim_Basis_ML_leer.sim"): Physik, Netz-Regeln, Reports und Ablauf sind
//  fertig eingerichtet, aber es steckt kein Profil darin. Das Makro arbeitet
//  ab:
//
//       1  Kandidatenordner und Uebersichtsdatei lesen, die Basis-Sim pruefen
//          (Bezugswerte von Cl, Cd und Inlet gleich? Cl und Cd werden auf
//          den Profilrand, Cp auf die Werte von Cl gesetzt)
//       2  geometrie.step importieren
//       3  die Flaechen jedes neuen Parts zu einer Flaeche "Airfoil" vereinen
//       4  die neuen Parts "Airfoil_Master" nennen und in "Subtract" haengen
//          (ein altes Profil aus Handarbeit wird dabei ersetzt)
//       5  das Profil auf die richtige Hoehe stellen: Operation "Transform",
//          Verschiebung "Translate" - y = nase_ueber_strasse_mm
//       6  vernetzen, das Profil dem Rand "Airfoil" und der Netz-Regel
//          "Airfoil" zuordnen, pruefen ob alle Raender da sind
//       7  nachmessen: liegt der tiefste Punkt des Profils wirklich auf dem
//          Bodenabstand (45 mm)? Sonst Abbruch statt falscher Zahlen
//       8  rechnen, bis ein Abbruchkriterium greift
//       9  nachsehen, WELCHES Kriterium gegriffen hat
//      10  Cl, Cd, YPlus Max, Cp Min auslesen, Cl und Cd ueber die letzten
//          200 Schritte mitteln, Plausibilitaet pruefen
//      11  Bilder aller Szenen, auf Wunsch die Simulation als fall.sim
//      12  ERGEBNIS.txt in den Kandidatenordner schreiben
//
//  Warum das Profil erst in Star-CCM+ angehoben wird
//  -------------------------------------------------
//  In jeder STEP liegt die Nase des Hauptelements im Ursprung (0, 0, 0) -
//  Vorgabe Marco, 11.11.2026. Ueber der Strasse muss aber der TIEFSTE Punkt
//  auf 45 mm stehen (30 mm Regelwerk + 15 mm Sicherheit), und der liegt beim
//  kopfueber eingebauten Profil je nach Form 10 bis 60 mm unter der Nase.
//  Das Werkzeug rechnet fuer jeden Kandidaten aus, wie hoch die Nase stehen
//  muss, und schreibt es als nase_ueber_strasse_mm in die Uebersicht. Das
//  Makro setzt genau diesen Wert in die Verschiebung der Transform-Operation
//  und misst danach in Star-CCM+ nach.
//
//  Den Kandidatenordner bekommt das Makro ueber die Umgebungsvariable
//  FSE_FALL. Die setzt das Python-Werkzeug (fse_aero/starccm.py) bzw. die
//  Testlauf-Dateien beim Start.
//
//  Die Basis-Simulation wird NIE gespeichert. Jeder Kandidat beginnt also mit
//  genau derselben Datei, egal was beim vorigen schiefging. Mit
//  FSE_SIM_SPEICHERN=1 wird die fertige Rechnung als fall.sim in den
//  Kandidatenordner gelegt - auch, wenn etwas schiefging (zur Fehlersuche).
//
//  Was immer passiert: Am Ende liegt eine ERGEBNIS.txt im Ordner. Entweder
//  mit "status = ok" und den Zahlen, oder mit "status = fehler" und dem
//  Schritt, an dem es scheiterte. Die Schleife zaehlt den Kandidaten dann als
//  gescheitert und macht mit dem naechsten weiter.
//
//  Fuer die naechsten Jahrgaenge
//  -----------------------------
//  Alle Namen aus der Basis-Simulation stehen gesammelt im Block NAMEN. Wer
//  in der Basis-Simulation etwas umbenennt, aendert es dort - nirgends sonst.
//
//  [V17.1, 15.11.2026] Das Makro versteht zwei Basis-Sims und erkennt selbst,
//  welche es vor sich hat: die bisherige (Subtract, Transform, Cl, Cd, ...)
//  und die neue "2D_Basis_Frontfluegel_v1.sim", in der alles, was spaeter je
//  Anstellwinkel kopiert wird, auf _Master endet (Subtract_Master, Cl_Master,
//  ...).
//
//  [V18 Stufe 1, 15.11.2026] Anstellwinkel auf der neuen Basis, Ablauf nach
//  Phi: Die Basis enthaelt nur EINE Kette, die Vorlage (Master). Das Makro
//  kopiert sie fuer JEDEN Winkel der Uebersicht - auch fuer 0 Grad - und
//  nennt die Kopien ..._AOA_01, ..._AOA_02, ... (kettenAnlegen): fuenf
//  Operationen, eine Region mit ihren Raendern, Reports, Monitore, Plots und
//  Abbruchkriterien. Jede Kopie holt sich ihre Teile ueber Namensabfragen
//  ("enthaelt Transform_AOA_01"), so wie es Laurenz in seiner Kette AOA_1
//  von Hand eingerichtet hatte. Vorlage dafuer war die Aufnahme
//  Aufnahme_Kopieren.java (Marco, 15.11.2026).
//  Mit FSE_NUR_VORBEREITEN=1 kopiert, vernetzt, misst und SPEICHERT das Makro
//  nur (zum Ansehen, erster echter Lauf 15.11.2026: drei Winkel in 73 s).
//  [V18 Stufe 2] Ohne diese Einstellung rechnet es danach alle Ketten in
//  EINER Rechnung und liest je Winkel aus (konfig_<i>_... in ERGEBNIS.txt).
//  Die Vorlage rechnet vorerst mit: Sie steht auf 0 Grad wie die Kopie fuer
//  0 Grad - beide muessen dasselbe ergeben (kontrolle_0grad_...). Die Zahlen
//  ohne "konfig_" davor sind die der Vorlage.
//
//  [V19, 15.11.2026] Netz ausprobieren, ohne die Basis-Sim anzufassen: Liegt im
//  Kandidatenordner eine Datei netzrezept.txt, stellt das Makro die dort
//  genannten Netz-Einstellungen in der Arbeitskopie um, bevor es vernetzt
//  (netzRezeptAnwenden - welche Zeilen es gibt, steht dort). Zusammen mit
//  FSE_NUR_VORBEREITEN=1 (geht jetzt auch ohne Anstellwinkel) entsteht in
//  unter einer Minute ein Netz mit Nahaufnahmen der Nase, der Spalte und
//  der Hinterkante (netz_*.png). Gefaellt ein Rezept, kommen seine Werte
//  fest in die Basis-Sim.
//
//  [V20, 17.11.2026] Rechenzeit und Mittelwert, abgestimmt mit Phi: Die
//  Auswertung der Studie "Ziel cL 3" zeigte, dass 0 und +2 Grad oft dauerhaft
//  schwingen (Abloesung) und deshalb fast jede Rechnung bis 6000 Schritte lief,
//  waehrend das Mittel ueber die letzten 200 Schritte bei Schwingungen von bis
//  zu 700 Schritten Periode bis zu 35 % daneben lag. Jetzt:
//    - Maximum Steps setzt das Makro auf MAX_SCHRITTE (4000); die Basis-Sim
//      bleibt unveraendert, ein Netzrezept (lauf_max_schritte) geht vor.
//    - Endet die Rechnung an Maximum Steps, wird ueber die letzten
//      MITTELN_UNRUHIG (1000) Iterationen gemittelt, sonst wie bisher ueber
//      MITTELN_RUHIG (200). Gemittelt wird je Iteration, nicht je CSV-Zeile
//      (der Plot-Export liefert teils nur jede 2. oder 3. Iteration).
//    - ERGEBNIS.txt nennt dazu makro_version, max_schritte, gemittelt_ueber.
//
//  [V21, 17.11.2026] Bilder je Anstellwinkel in Phis Ordnerstruktur:
//  Bilder/<Groesse>/AoA_<Winkel>/nah.jpg und nachlauf.jpg (1920 Pixel breit).
//  Die Szenen der Basis zeigen die Vorlage; das Makro stellt sie je Winkel
//  kurz auf die Region der Kette um und danach zurueck (winkelBilderAblegen).
//
//  [V22, 19.11.2026] Weniger Dateien, schaerfere Bilder (Wunsch Marco):
//    - Bilder je Winkel jetzt 3840 x 2160 (nah) und 3840 x 1280 (Nachlauf).
//    - Die Bilder der Vorlage (bild_<Szene>_Master_*.png) entfallen - sie
//      zeigten dasselbe wie die 0-Grad-Bilder je Winkel. Nur die Netz-Szene
//      bekommt sie noch, in Bilder/Netz/AoA_+0.0/nah.png und nachlauf.png.
//      Gelingt kein einziges Winkelbild, kommen zur Sicherheit die alten
//      Bilder der Vorlage (wie bis V21).
//    - Die Nahaufnahmen des Netzes (netz_*.png) liegen in Bilder/Netzdetails/.
//
//  [V23, 19.11.2026] Residuen (Wunsch Phi): Der Residuenplot der Basis wird
//  als residuen.csv und als Bild Bilder/Residuen/residuen.png abgelegt. In
//  ERGEBNIS.txt stehen residuum_<gleichung> (letzter Wert), residuum_max und
//  residuum_max_name. Alle Winkel laufen in einer Simulation, die Residuen
//  gelten also fuer alle Winkel zusammen. RESIDUUM_GRENZE (0 = aus) koppelt
//  "konvergiert" an das groesste Endresiduum, sobald die Schwelle feststeht.
//
//  [V24, 20.11.2026] Wandwerte (Wunsch Marco: wo liegt das hoechste y+, wo
//  loest die Stroemung ab?): Je Winkel eine Tabelle wand_AOA_k.csv (bei nur
//  einem Winkel wand.csv) mit Lage, Wall y+, Wandschubspannung (x, y) und Cp
//  je Flaechenelement des Randes Airfoil. Ausgewertet wird sie im Werkzeug
//  (fse_aero.wand): Ort des hoechsten y+, Anteil mit y+ > 1, Abloesung je
//  Element; im AeroTool die Bildart "Wand".
//
//  [V25, 22.11.2026] Netzfehler "Auto source mesher does not support
//  vertex-connected source surfaces and prism meshing" (DD-Laeufe v2 und v4,
//  je INITIAL_0007, etwa jede zwanzigste Variante): Das Makro vernetzt dann
//  noch einmal mit leicht geaendertem Abstand der Operation Offset (x0,93,
//  dann x1,08). Klappt es, steht netz_ausweg = offset_x0.93 (bzw. x1.08) in
//  ERGEBNIS.txt; sonst bleibt es beim urspruenglichen Fehler.
//
//  Befehle, die sich zwischen Star-CCM+-Versionen unterscheiden koennen,
//  stehen jeweils allein in einer kleinen Methode und sind mit [V1] bis [V11]
//  markiert. Meldet die Entwicklungsumgebung (NetBeans) dort einen Fehler,
//  ist das die Stelle zum Anpassen: den Schritt einmal in Star-CCM+ mit
//  "File > Macro > Start Recording" aufnehmen und die aufgezeichnete Zeile
//  uebernehmen. Sonst nichts aendern.
//
//  Jeder Schritt schreibt eine Zeile mit [FSE] ins Protokoll (star.log im
//  Kandidatenordner). Bleibt etwas haengen, steht dort der letzte Schritt.
//
//  Der Code ist bewusst in Java 8 geschrieben - das versteht jede
//  Star-CCM+-Version der letzten Jahre. Gegen die Bibliotheken von
//  Star-CCM+ 2606 (21.04) uebersetzt.
// ===========================================================================
package macro;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

import star.base.neo.*;
import star.base.query.CompoundOperator;
import star.base.query.CompoundPredicate;
import star.base.query.NameOperator;
import star.base.query.NamePredicate;
import star.base.query.Query;
import star.base.query.QueryPredicate;
import star.base.report.*;
import star.common.*;
import star.flow.ForceCoefficientReport;
import star.flow.PressureCoefficientFunction;
import star.flow.VelocityMagnitudeProfile;
import star.meshing.*;
import star.surfacetools.OffsetPartsOperation;
import star.vis.*;

public class FseFall extends StarMacro {

    // -----------------------------------------------------------------------
    // NAMEN - muessen exakt so in der Basis-Simulation stehen
    // -----------------------------------------------------------------------
    static final String PART_FARFIELD = "Farfield";
    /**
     * So heisst das importierte Profil. Die Operationen "Transform" und
     * "Offset" der Basis-Sim holen es sich ueber eine Namensabfrage
     * ("enthaelt Airfoil_Master") - deshalb ist dieser Name wichtig.
     * Weitere Teile heissen "Airfoil_Master 2", "Airfoil_Master 3", ...
     */
    static final String PART_PROFIL = "Airfoil_Master";
    static final String FLAECHE_PROFIL = "Airfoil";
    /**
     * [V17.1] Die sechs Namen OPERATION_... und REPORT_... sind nicht mehr
     * fest: namenWaehlen() stellt sie beim Start passend zur Basis-Sim ein.
     *   alte Basis (bis Netz3):              Subtract, Transform, Cl, Cd,
     *                                         "YPlus Max", "Cp Min"
     *   neue Basis (2D_Basis_Frontfluegel_v1, 15.11.2026): alles, was spaeter
     *   je Winkel kopiert wird, endet auf _Master - Subtract_Master,
     *   Transform_Master, Cl_Master, Cd_Master, YPlusMax_Master, CpMin_Master
     * Erkannt wird die neue Basis an der Operation "Subtract_Master".
     */
    static String OPERATION_SUBTRACT = "Subtract";
    static String OPERATION_TRANSFORM = "Transform";
    /** Der Ergebnis-Part von Subtract heisst in beiden Basis-Sims "Subtract". */
    static final String PART_ERGEBNIS = "Subtract";
    static final String ENDUNG_MASTER = "_Master";
    static final String VERSCHIEBUNG = "Translate";
    /** Die Region. Gibt es sie nicht, aber nur eine einzige Region, gilt die. */
    static final String REGION = "Fluid_Master";
    static final String[] RAENDER = {"Inlet", "Outlet", "Top", "Ground", "Airfoil"};
    /** Der Rand, auf dem Cl, Cd, y+ und Cp gemessen werden. */
    static final String RAND_AIRFOIL = "Airfoil";
    /** Hier stroemt die Luft ein - ihre Geschwindigkeit ist der Bezug fuer Cl, Cd, Cp. */
    static final String RAND_INLET = "Inlet";
    /** Die Netz-Regel (Surface Control) fuer die feine Vernetzung am Profil. */
    static final String REGEL_PROFIL = "Airfoil";
    static String REPORT_CL = "Cl";
    static String REPORT_CD = "Cd";
    static String REPORT_YPLUS = "YPlus Max";
    static String REPORT_CPMIN = "Cp Min";
    /** Interner Name der Feldfunktion "Pressure Coefficient" (Cp in Bildern und Cp Min). */
    static final String FELDFUNKTION_CP = "PressureCoefficient";
    /**
     * Die Plots, aus denen der Verlauf gelesen wird. Star-CCM+ nennt sie je
     * nach Weg "Cl Monitor Plot" oder einfach "Cl Monitor" - der erste
     * vorhandene Name gilt.
     */
    static final String[] PLOT_CL = {"Cl Monitor Plot", "Cl Monitor"};
    static final String[] PLOT_CD = {"Cd Monitor Plot", "Cd Monitor"};
    static final String KRITERIUM_NOTBREMSE = "Maximum Steps";
    /**
     * [V17] Anstellwinkel-Sweep (Phi, 13./14.11.2026): Jede Variante wird bei
     * mehreren Winkeln gerechnet, alle Konfigurationen in DIESER Rechnung,
     * jede in einer eigenen Region. 0 Grad rechnet die Master-Kette; jeder
     * weitere Winkel braucht eine "Kette" wie AOA_1 in der Basis-Sim -
     * dieselben Objekte mit dem Zusatz _AOA_1, _AOA_2, ...:
     *   Operation  Transform_AOA_k  (neue Teile erzeugen; Eingang wie
     *                                "Transform": Airfoil_Master*, Refinement*)
     *   Operation  Subtract_AOA_k   (Farfield minus die gedrehten Profilteile -
     *                                setzt das Makro)
     *   Vernetzung, die das Ergebnis von Subtract_AOA_k vernetzt, mit Regel "Airfoil"
     *   Region     Fluid_AOA_k      mit denselben Raendern wie Fluid_Master
     *   Reports    Cl_AOA_k, Cd_AOA_k, Cp Min_AOA_k (YPlus Max_AOA_k, wenn es ihn gibt)
     *   Plots      "Cl_AOA_k Monitor Plot" oder "Cl_AOA_k Monitor" (ebenso Cd)
     * Drehung und Hoehe je Winkel stellt das Makro aus der Uebersicht ein.
     */
    static final String KETTE_ZUSATZ = "_AOA_";
    static final String REGION_KETTE = "Fluid";
    /**
     * [V18] Die Operationen der Vorlage in der neuen Basis, in der
     * Reihenfolge, in der sie ausgefuehrt werden - jeweils mit der Endung
     * _Master. Die Kopie fuer Winkel 1 heisst Transform_AOA_01 usw.
     */
    static final String[] KETTE_OPERATIONEN = {"Transform", "Offset", "Subtract", "Badge", "Mesh"};
    /** Teile, die mit dem Fluegel wandern: die Verfeinerungsbloecke ... */
    static final String PART_VERFEINERUNG = "Refinement";

    // -----------------------------------------------------------------------
    // ZAHLEN
    // -----------------------------------------------------------------------
    /** Ueber so viele Schritte werden Cl und Cd am Ende gemittelt. */
    static final int MITTELN_RUHIG = 200;
    /** [V20] Endet die Rechnung an Maximum Steps (Stroemung schwingt), ueber so viele Iterationen. */
    static final int MITTELN_UNRUHIG = 1000;
    /** [V20] "Maximum Steps", das das Makro in der Arbeitskopie setzt (vorher 6000 in der Basis). */
    static final int MAX_SCHRITTE = 4000;
    /** [V20] Steht in ERGEBNIS.txt, damit spaetere Auswertungen die Laeufe auseinanderhalten. */
    static final String MAKRO_VERSION = "V25";
    /**
     * Schwankt Cl in den letzten Schritten um mehr als diesen Anteil um seinen
     * Mittelwert, ist die Stroemung nicht zur Ruhe gekommen (abreissende,
     * flatternde Stroemung). Dann ist der Mittelwert keine verlaessliche Zahl,
     * und der Kandidat wird als Fehler gemeldet. Startwert, bei Bedarf anpassen.
     */
    static final double STREUUNG_GRENZE = 0.05;
    /**
     * [V23] Residuen (Wunsch Phi, 19.11.2026). Der Residuenplot der Basis wird
     * als residuen.csv (das Werkzeug legt sie nach Daten/) und als Bild
     * Bilder/Residuen/residuen.png abgelegt; die Endwerte je Gleichung stehen
     * in ERGEBNIS.txt. Ist RESIDUUM_GRENZE groesser als 0, zaehlt eine Rechnung
     * nur dann als "konvergiert", wenn das groesste Endresiduum darunter
     * liegt. 0 = aus (Schwelle noch mit Phi festlegen).
     */
    static final double RESIDUUM_GRENZE = 0.0;
    static final String RESIDUEN_DATEI = "residuen.csv", RESIDUEN_ORDNER = "Residuen";
    static final String[] RESIDUEN_PLOTS = {"Residuals", "Residuen"};
    static final int RESIDUEN_BILD_BREITE = 1920, RESIDUEN_BILD_HOEHE = 1080;
    /** [V24] Wandwerte je Winkel: wand.csv bzw. wand_AOA_k.csv (das Werkzeug legt sie nach Daten/). */
    static final String WAND_DATEI = "wand";
    /**
     * Cl ist hier Kraft durch Staudruck je Meter Spannweite (Referenzflaeche
     * 1 m^2). Fuer einen Frontfluegel liegt der Betrag grob zwischen 0,1 und 3.
     * Liegt er weit ausserhalb, ist fast sicher die Einheit beim Import falsch
     * (STEP in mm, als m gelesen: Fluegel 1000-fach zu gross).
     */
    static final double CL_BETRAG_MIN = 0.01;
    static final double CL_BETRAG_MAX = 50.0;
    /**
     * So genau muss der tiefste Punkt nach dem Anheben auf dem Bodenabstand
     * liegen, in Millimetern. Gemessen wird an den Mittelpunkten der
     * Randflaechen des Netzes - die liegen an der flachen Unterseite einen
     * Hauch ueber der echten Kontur, deshalb nicht enger.
     */
    static final double HOEHE_TOLERANZ_MM = 0.5;
    /** [V18] So nah muessen Vorlage und Kopie bei 0 Grad beieinander liegen (Prozent). */
    static final double KONTROLLE_PROZENT = 0.5;
    /**
     * Bezugswerte (Geschwindigkeit, Dichte, Flaeche) in Cl, Cd, Cp und am
     * Inlet duerfen hoechstens um diesen Anteil voneinander abweichen.
     */
    static final double BEZUG_TOLERANZ = 1e-6;
    /**
     * Szenenbilder (12.11.2026, Wunsch Marco: naeher ans Profil, hohe
     * Aufloesung, Speicher egal). Je Szene zwei Bilder:
     *   _nah       Profil formatfuellend, etwas Strasse und Vorlauf
     *   _nachlauf  etwas vor dem Profil bis weit dahinter (Nachlauf)
     * Die Ausschnitte richten sich nach dem Profil selbst (Min/Max der
     * Flaechenmittelpunkte am Rand Airfoil) - jede Fluegellaenge passt.
     */
    static final int BILD_BREITE = 3840;
    static final int BILD_HOEHE_NAH = 2160;
    static final int BILD_HOEHE_NACHLAUF = 1280;
    /** Ausschnitt "nah": so viel Fluegellaenge L vor / hinter / ueber dem Profil. */
    static final double NAH_VORN = 0.15, NAH_HINTEN = 0.35, NAH_OBEN = 0.25;
    /** Ausschnitt "nachlauf": so viel L vor / hinter / ueber dem Profil. */
    static final double NACHLAUF_VORN = 0.4, NACHLAUF_HINTEN = 3.0, NACHLAUF_OBEN = 0.6;
    /** [V19] Nahaufnahmen des Netzes: Bildgroesse und halbe Bildbreite in Metern. */
    static final int NETZBILD_BREITE = 2560, NETZBILD_HOEHE = 1440;
    /**
     * [V21] Bilder je Anstellwinkel (Phis Ordnerstruktur): Bilder/<Groesse>/AoA_<Winkel>/nah.jpg
     * und nachlauf.jpg - kleiner als die Bilder der Vorlage (3 Winkel x 3 Szenen x 2 Ausschnitte
     * je Kandidat), als JPEG. Kann Star kein JPEG, wird es PNG.
     */
    static final String BILDER_ORDNER = "Bilder";
    static final int WINKELBILD_BREITE = 3840, WINKELBILD_HOEHE_NAH = 2160, WINKELBILD_HOEHE_NACHLAUF = 1280;
    /** [V22] Unterordner von Bilder/ fuer die Netz-Szene und die Netz-Nahaufnahmen. */
    static final String NETZ_ORDNER = "Netz", NETZDETAIL_ORDNER = "Netzdetails";
    static final double NETZBILD_SPALT_M = 0.030, NETZBILD_NASE_M = 0.025, NETZBILD_KANTE_M = 0.012;
    /** Engere Ausschnitte: der Spalt selbst und die Nase des Folgeelements ganz nah. */
    static final double NETZBILD_SPALT_NAH_M = 0.014;

    // -----------------------------------------------------------------------
    // Dateinamen im Kandidatenordner - wie im Python-Werkzeug
    // -----------------------------------------------------------------------
    /** [V19] Netz-Einstellungen zum Ausprobieren - nur wenn die Datei im Kandidatenordner liegt. */
    static final String NETZREZEPT_DATEI = "netzrezept.txt";
    /**
     * [V19] Wandschichten (Prism Layer) im Netzrezept: Name der Zeile -> Name
     * der Einstellung in Star-CCM+ (Klasse in star.prismmesher). Das Makro
     * sucht die Einstellung ueber diesen Namen in der Netz-Regel; die Klassen
     * selbst werden nicht importiert.
     */
    static final String[][] PRISM_EINSTELLUNGEN = {
        {"regel_prism_schichten", "NumPrismLayers"},                          // Number of Prism Layers
        {"regel_prism_dicke_mm", "PrismThickness"},                           // Prism Layer Total Thickness
        {"regel_prism_streckung", "PrismLayerStretching"},                    // Prism Layer Stretching
        {"regel_prism_spaltfuellung_prozent", "PrismLayerGapFillPercentage"}, // Gap Fill Percentage
        {"regel_prism_mindestdicke_prozent", "PrismLayerMinimumThickness"},   // Minimum Thickness Percentage
        {"regel_prism_schichtabbau_prozent", "PrismLayerReductionPercentage"}, // Layer Reduction Percentage
        {"regel_prism_kernverhaeltnis", "PrismLayerCoreLayerAspectRatio"}     // Near Core Layer Aspect Ratio
    };
    static final String PRISM_WERTE = "CustomPrismValuesManager";
    static final String STEP_DATEI = "geometrie.step";
    static final String ERGEBNIS_DATEI = "ERGEBNIS.txt";
    static final String SIM_DATEI = "fall.sim";

    // Woran gerade gearbeitet wird - steht im Fehlerfall in ERGEBNIS.txt.
    private String schritt = "Start";
    private Simulation sim;
    /** Ist schon Geometrie importiert? Erst dann lohnt sich fall.sim. */
    private boolean geometrieDa = false;
    /** [V14] Ist schon gerechnet? Dann lohnen Bilder auch, wenn danach etwas scheitert. */
    private boolean gerechnet = false;
    /** [V17] Die Konfigurationen des Anstellwinkel-Sweeps - null ohne Sweep. */
    private List<Kette> ketten = null;
    /** [V17.1] Neue Basis-Sim (Namen mit _Master)? */
    private boolean neueBasis = false;
    /** [V18] Nur vorbereiten: Ketten anlegen, vernetzen, speichern - nicht rechnen. */
    private boolean nurVorbereiten = false;
    /** [V18] Was die Netz-Regeln der Vorlage auswaehlen (Name der Regel -> Namen), vor dem Kopieren. */
    private Map<String, List<String>> regelInhalt = new LinkedHashMap<String, List<String>>();
    /** [V18] Die Ausgabe-Teile von Offset_Master (in der Basis: "Offset"). */
    private List<String> offsetTeile = new ArrayList<String>();
    private boolean verdrahtungGemeldet = false;
    /** [V19] Wo die Nase des Hauptelements nach dem Verschieben steht (x, y in Metern). */
    private double[] nasePosition = null;

    @Override
    public void execute() {
        sim = getActiveSimulation();
        long beginn = System.currentTimeMillis();

        // Die Umgebungsvariable setzt das Python-Werkzeug. Die
        // Systemeigenschaft ist nur fuer die Pruefung ohne Star-CCM+ da.
        String ordnerName = System.getProperty("fse.fall", System.getenv("FSE_FALL"));
        if (ordnerName == null || ordnerName.trim().isEmpty()) {
            melde("FSE_FALL ist nicht gesetzt - kein Kandidatenordner, nichts zu tun.");
            melde("Das Makro wird vom Python-Werkzeug gestartet, nicht von Hand.");
            return;
        }
        File ordner = new File(ordnerName.trim());
        Ergebnis ergebnis = new Ergebnis(new File(ordner, ERGEBNIS_DATEI));
        boolean speichern = "1".equals(System.getProperty("fse.speichern",
                System.getenv("FSE_SIM_SPEICHERN")));
        nurVorbereiten = "1".equals(System.getProperty("fse.vorbereiten",
                System.getenv("FSE_NUR_VORBEREITEN")));

        try {
            fall(ordner, ergebnis, speichern);
        } catch (Throwable fehler) {
            // Wirklich alles abfangen: Ohne ERGEBNIS.txt wuesste die Schleife
            // nicht, warum dieser Kandidat nichts geliefert hat.
            String text = fehler.getClass().getSimpleName()
                    + (fehler.getMessage() == null ? "" : ": " + fehler.getMessage());
            melde("FEHLER bei '" + schritt + "': " + text);
            ergebnis.fehler(schritt + " - " + text);
            // Zur Fehlersuche: den Stand speichern, an dem es scheiterte.
            // [V14] Scheitert es nach der Rechnung (z. B. Stroemung nicht zur
            // Ruhe), zeigen die Bilder am schnellsten, warum.
            if (gerechnet) {
                try {
                    bilderAblegen(ordner, false);
                } catch (Throwable bildFehler) {
                    melde("Bilder nach dem Fehler nicht moeglich: " + bildFehler.getMessage());
                }
            }
            // [V18] Beim Vorbereiten immer speichern - an der Datei sieht man,
            // wie weit das Kopieren gekommen ist.
            if ((speichern && geometrieDa) || nurVorbereiten) {
                if (nurVorbereiten && !verdrahtungGemeldet) {
                    verdrahtungMelden();
                }
                simSpeichern(ordner);
            }
        } finally {
            ergebnis.setze("dauer_s", (System.currentTimeMillis() - beginn) / 1000.0);
            try {
                ergebnis.schreibe();
                melde("ERGEBNIS.txt geschrieben: status = " + ergebnis.status());
            } catch (IOException fehler) {
                melde("ERGEBNIS.txt liess sich nicht schreiben: " + fehler.getMessage());
            }
        }
    }

    /** Der eigentliche Ablauf. Jeder Fehler fliegt nach execute() hoch. */
    private void fall(File ordner, Ergebnis ergebnis, boolean speichern) throws Exception {
        // ---- 1 -------------------------------------------------------------
        schritt("1/12 Kandidatenordner lesen");
        if (!ordner.isDirectory()) {
            throw new IllegalStateException("Ordner gibt es nicht: " + ordner);
        }
        Map<String, String> uebersicht = Uebergabe.lies(Uebergabe.findeUebersicht(ordner));
        ergebnis.uebernimm(uebersicht, "generation");
        ergebnis.uebernimm(uebersicht, "kandidat");
        ergebnis.uebernimm(uebersicht, "anzahl_elemente");
        double boden = Uebergabe.zahl(uebersicht, "bodenabstand_mm",
                "die Uebersicht nennt keinen Bodenabstand - der Ordner ist nicht fuer die Simulation gebaut");
        double nase = Uebergabe.zahl(uebersicht, "nase_ueber_strasse_mm",
                "nase_ueber_strasse_mm fehlt in der Uebersicht - Ordner mit einem Werkzeug vor dem "
                + "11.11.2026 erzeugt? Geometrie neu bauen (python -m fse_aero.cli ...)");
        ergebnis.setze("bodenabstand_mm", boden);
        ergebnis.setze("nase_ueber_strasse_mm", nase);
        File step = new File(ordner, STEP_DATEI);
        if (!step.isFile()) {
            throw new IllegalStateException(STEP_DATEI + " fehlt im Kandidatenordner");
        }
        melde("Kandidat " + uebersicht.get("generation") + "/" + uebersicht.get("kandidat")
                + ", " + uebersicht.get("anzahl_elemente") + " Element(e), Nase "
                + String.format(Locale.ROOT, "%.2f", nase) + " mm ueber der Strasse");
        neueBasis = namenWaehlen();
        ergebnis.setze("basis_namen", neueBasis ? "master" : "alt");
        ketten = sweepLesen(uebersicht, nase);
        if (ketten != null) {
            StringBuilder s = new StringBuilder();
            for (Kette k : ketten) {
                s.append(s.length() == 0 ? "" : ", ").append(k.name());
            }
            melde("Anstellwinkel-Sweep: " + ketten.size() + " Konfigurationen - " + s);
        }
        schritt("1/12 Basis-Simulation pruefen");
        basisPruefen(ergebnis);
        ergebnis.setze("makro_version", MAKRO_VERSION);
        schrittGrenzeSetzen(MAX_SCHRITTE);
        File rezept = new File(ordner, NETZREZEPT_DATEI);
        if (rezept.isFile()) {
            schritt("1/12 Netzrezept anwenden");
            int zeilen = netzRezeptAnwenden(Uebergabe.lies(rezept));
            ergebnis.setze("netzrezept_zeilen", zeilen);
            schritt("1/12 Basis-Simulation pruefen");
        }
        if (neueBasis && ketten != null) {
            schritt("1/12 Ketten je Winkel anlegen");
            kettenAnlegen();
            schritt("1/12 Basis-Simulation pruefen");
        }
        if (ketten != null) {
            kettenPruefen();
        }
        ergebnis.setze("max_schritte", schrittGrenze());

        // ---- 2 -------------------------------------------------------------
        schritt("2/12 STEP importieren");
        SimulationPartManager parts = sim.get(SimulationPartManager.class);
        List<GeometryPart> vorher = new ArrayList<GeometryPart>(parts.getParts());
        importiereStep(step);
        geometrieDa = true;
        List<GeometryPart> neu = new ArrayList<GeometryPart>();
        for (GeometryPart p : parts.getParts()) {
            if (!vorher.contains(p)) {
                neu.add(p);
            }
        }
        if (neu.isEmpty()) {
            throw new IllegalStateException("Import hat keinen neuen Part angelegt");
        }
        neu = sammelPartsAufloesen(parts, neu);
        melde("importiert: " + neu.size() + " Part(s)");

        // ---- 3 -------------------------------------------------------------
        schritt("3/12 Profilflaechen vereinen");
        for (GeometryPart p : neu) {
            flaechenVereinen(p);
        }

        // ---- 4 -------------------------------------------------------------
        // Liegt aus Handarbeit schon ein Profil in der Basis-Sim, wird es
        // ersetzt: erst aus "Subtract" nehmen, dann loeschen, dann erst den
        // Namen vergeben - sonst gaebe es kurz zwei "Airfoil_Master".
        schritt("4/12 Profil einhaengen");
        List<GeometryPart> alt = new ArrayList<GeometryPart>();
        for (GeometryPart p : vorher) {
            if (p.getPresentationName().startsWith(PART_PROFIL)) {
                alt.add(p);
            }
        }
        GeometryPart farfield = parts.getPart(PART_FARFIELD);
        SubtractPartsOperation subtract = (SubtractPartsOperation)
                sim.get(MeshOperationManager.class).getObject(OPERATION_SUBTRACT);
        List<GeometryPart> eingaenge = new ArrayList<GeometryPart>();
        for (Object o : subtract.getInputGeometryObjects().getObjects()) {
            if (o instanceof GeometryPart && !alt.contains(o) && !eingaenge.contains(o)) {
                eingaenge.add((GeometryPart) o);
            }
        }
        if (!eingaenge.contains(farfield)) {
            eingaenge.add(0, farfield);
        }
        eingaenge.addAll(neu);
        subtractEingaengeSetzen(subtract, farfield, eingaenge);
        if (!alt.isEmpty()) {
            parts.removeObjects(alt);
            melde("altes Profil ersetzt: " + namen(alt));
        }
        for (int i = 0; i < neu.size(); i++) {
            neu.get(i).setPresentationName(i == 0 ? PART_PROFIL : PART_PROFIL + " " + (i + 1));
        }
        melde("Subtract: " + namen(eingaenge));

        // ---- 5 -------------------------------------------------------------
        schritt("5/12 Profil auf die Hoehe stellen");
        double[] schub = verschiebungSetzen(nase / 1000.0);
        nasePosition = new double[] {schub[0], schub[1]};
        melde(String.format(Locale.ROOT,
                "Translate = (%.4f | %.4f | %.4f) m - Nase %.2f mm ueber der Strasse",
                schub[0], schub[1], schub[2], nase));
        if (ketten != null) {
            for (Kette k : ketten) {
                if (!k.istMaster()) {
                    drehungSetzen(k, schub[0], nase);
                }
            }
        }

        // ---- 6 -------------------------------------------------------------
        // Erst vernetzen, damit es die Ergebnisflaechen von "Subtract" gibt,
        // dann zuordnen. Hat die Zuordnung etwas geaendert (die Regel wirkt
        // aufs Netz), wird noch einmal vernetzt.
        schritt("6/12 Vernetzen");
        vernetzen();
        if (ketten != null) {
            // Erst nach dem ersten Vernetzen gibt es die gedrehten Kopien;
            // jetzt bekommt jede Kette genau ihre in Subtract_AOA_k.
            boolean umgehaengt = false;
            for (Kette k : ketten) {
                if (!k.istMaster()) {
                    umgehaengt |= ketteEinhaengen(k);
                    if (neueBasis) {
                        umgehaengt |= ketteTeileSetzen(k);
                    }
                }
            }
            if (umgehaengt) {
                melde("Ketten-Subtract geaendert - noch einmal vernetzen");
                vernetzen();
            }
        }
        boolean geaendert = profilZuordnen();
        if (ketten != null) {
            for (Kette k : ketten) {
                if (!k.istMaster()) {
                    geaendert |= ketteZuordnen(k);
                    if (neueBasis) {
                        geaendert |= ketteFlaechenSetzen(k);
                    }
                }
            }
        }
        if (geaendert) {
            melde("Zuordnung geaendert - noch einmal vernetzen");
            vernetzen();
        }
        raenderPruefen(region());
        if (netzAusweg != null) {
            ergebnis.setze("netz_ausweg", netzAusweg);
        }
        if (ketten != null) {
            for (Kette k : ketten) {
                if (!k.istMaster()) {
                    raenderPruefen(region(k.region()));
                }
            }
        }

        // ---- 7 -------------------------------------------------------------
        schritt("7/12 Hoehe nachmessen");
        double tiefster = 1000.0 * tiefsterPunktProfil();
        ergebnis.setze("tiefster_punkt_mm", tiefster);
        melde(String.format(Locale.ROOT, "tiefster Punkt %.2f mm ueber der Strasse (soll %.2f)",
                tiefster, boden));
        if (Math.abs(tiefster - boden) > HOEHE_TOLERANZ_MM) {
            throw new IllegalStateException(String.format(Locale.ROOT,
                    "tiefster Punkt %.2f mm statt %.2f mm ueber der Strasse - erfasst die "
                    + "Operation %s das Profil '%s' (Namensabfrage)? Steht die Strasse bei y = 0?",
                    tiefster, boden, OPERATION_TRANSFORM, PART_PROFIL));
        }
        List<String> hoehenFehler = new ArrayList<String>();
        if (ketten != null) {
            for (Kette k : ketten) {
                if (k.istMaster()) {
                    k.tiefsterGemessenMm = tiefster;
                    continue;
                }
                try {
                    k.tiefsterGemessenMm = 1000.0 * profilExtrem(region(k.region()), 1, false);
                } catch (RuntimeException nichtMessbar) {
                    if (!nurVorbereiten) {
                        throw nichtMessbar;
                    }
                    hoehenFehler.add(k.name() + ": Hoehe nicht messbar (" + nichtMessbar.getMessage() + ")");
                    continue;
                }
                melde(String.format(Locale.ROOT, "%s: tiefster Punkt %.2f mm (soll %.2f)",
                        k.name(), k.tiefsterGemessenMm, k.tiefsterMm));
                if (Math.abs(k.tiefsterGemessenMm - k.tiefsterMm) > HOEHE_TOLERANZ_MM) {
                    String text = String.format(Locale.ROOT,
                            "%s: tiefster Punkt %.2f mm statt %.2f mm - nimmt %s die Profilteile "
                            + "aus '%s' (Namensabfrage wie bei '%s'), und erzeugt sie neue Teile?",
                            k.name(), k.tiefsterGemessenMm, k.tiefsterMm, k.transform(),
                            PART_PROFIL, OPERATION_TRANSFORM);
                    if (!nurVorbereiten) {
                        throw new IllegalStateException(text);
                    }
                    // Beim Vorbereiten erst alle Ketten messen - dann sieht man alles auf einmal.
                    hoehenFehler.add(text);
                }
            }
        }

        // [V19] Zellenzahl der Vorlage - auch bei echten Rechnungen, fuer Netzvergleiche.
        double zellenMaster = zellenZaehlen(region());
        ergebnis.setze("zellen_master", zellenMaster);

        // ---- 8 (nur vorbereiten) -------------------------------------------
        if (nurVorbereiten) {
            schritt("8/12 Nur vorbereiten: speichern statt rechnen");
            int anzahlKetten = ketten == null ? 0 : ketten.size();
            ergebnis.setze("ketten_angelegt", anzahlKetten);
            // Zellen je Region: Jede Kette hat dasselbe Netz-Rezept wie die
            // Vorlage - die Zahlen muessen nahe beieinander liegen. Viel mehr
            // Zellen hiesse: in der kopierten Region steckt noch altes Netz.
            melde(String.format(Locale.ROOT, "Zellen: %s %.0f", REGION, zellenMaster));
            for (Kette k : ketten == null ? new ArrayList<Kette>() : ketten) {
                String p = "konfig_" + k.nummer + "_";
                double zellen = k.istMaster() ? zellenMaster : zellenZaehlen(region(k.region()));
                ergebnis.setze(p + "kette", k.istMaster() ? "Master" : k.zusatz.substring(1));
                ergebnis.setze(p + "winkel_grad", k.winkel);
                ergebnis.setze(p + "tiefster_punkt_mm", k.tiefsterGemessenMm);
                ergebnis.setze(p + "tiefster_soll_mm", k.tiefsterMm);
                ergebnis.setze(p + "zellen", zellen);
                melde(String.format(Locale.ROOT, "Zellen: %s %.0f", k.region(), zellen));
            }
            verdrahtungMelden();
            netzBilderAblegen(ordner, uebersicht);
            simSpeichern(ordner);
            if (!hoehenFehler.isEmpty()) {
                throw new IllegalStateException(hoehenFehler.size() + " Kette(n) stehen nicht richtig: "
                        + hoehenFehler);
            }
            ergebnis.vorbereitet();
            melde("Vorbereitet: vernetzt und nachgemessen, " + anzahlKetten + " Winkel-Ketten angelegt. "
                    + "Gerechnet wird in diesem Modus nicht.");
            return;
        }

        // ---- 8 -------------------------------------------------------------
        schritt("8/12 Rechnen");
        loesungZuruecksetzen();
        sim.getSolution().initializeSolution();
        sim.getSimulationIterator().run();
        gerechnet = true;
        int iterationen = aktuelleIteration();
        ergebnis.setze("iterationen", iterationen);
        melde("Rechnung beendet nach " + iterationen + " Schritten");

        // ---- 9 -------------------------------------------------------------
        schritt("9/12 Abbruchkriterium pruefen");
        boolean notbremse = kriteriumErfuellt(KRITERIUM_NOTBREMSE);
        ergebnis.setze("abbruch", notbremse ? "maximum_steps" : "standardabweichung");

        // ---- 10 ------------------------------------------------------------
        schritt("10/12 Ergebnisse auslesen");
        File csvCl = new File(ordner, "verlauf_cl.csv");
        File csvCd = new File(ordner, "verlauf_cd.csv");
        plotExportieren(PLOT_CL, csvCl);
        plotExportieren(PLOT_CD, csvCd);
        int fenster = notbremse ? MITTELN_UNRUHIG : MITTELN_RUHIG;
        double[] cl = Statistik.letzteSchritte(Statistik.lesVerlauf(csvCl), fenster);
        double[] cd = Statistik.letzteSchritte(Statistik.lesVerlauf(csvCd), fenster);
        if (cl.length == 0 || cd.length == 0) {
            throw new IllegalStateException("Verlauf von Cl oder Cd ist leer");
        }
        double clMittel = Statistik.mittel(cl);
        double cdMittel = Statistik.mittel(cd);
        double clStreuung = Statistik.relativeStreuung(cl);
        double cdStreuung = Statistik.relativeStreuung(cd);
        double yplus = reportWert(REPORT_YPLUS);
        double cpMin = reportWert(REPORT_CPMIN);

        // Cl zeigt nach oben; Abtrieb ist nach unten, also negativ. Die
        // Schleife will Abtrieb als positive Zahl.
        ergebnis.setze("abtrieb", -clMittel);
        ergebnis.setze("widerstand", cdMittel);
        ergebnis.setze("cl", clMittel);
        ergebnis.setze("cd", cdMittel);
        ergebnis.setze("cl_streuung", clStreuung);
        ergebnis.setze("cd_streuung", cdStreuung);
        ergebnis.setze("cp_min", cpMin);
        ergebnis.setze("yplus_max", yplus);
        ergebnis.setze("gemittelt_ueber", cl.length);
        // [V15] Abloesung: Anteil der Profiloberflaeche mit Rueckstroemung
        double rueck = rueckstroemungsAnteil();
        if (!Double.isNaN(rueck)) {
            ergebnis.setze("rueckstroemung", rueck);
            melde(String.format(Locale.ROOT, "Rueckstroemung an %.1f %% der Profiloberflaeche", 100 * rueck));
        }
        // [V24] Wandwerte der Vorlage (bei einem Sweep kommen die Winkel einzeln dazu)
        wandwerteExportieren(region(), new File(ordner, WAND_DATEI + ".csv"));
        melde(String.format(Locale.ROOT, "Cl %.4f (Streuung %.2f %%), Cd %.4f, y+ %.2f, Cp min %.2f",
                clMittel, 100 * clStreuung, cdMittel, yplus, cpMin));

        // [V23] Residuen ablegen (alle Winkel laufen in EINER Simulation -
        // die Residuen gelten fuer alle Winkel zusammen)
        double residuumMax = residuenExportieren(ordner, ergebnis);

        // Plausibilitaet
        boolean ruhig = clStreuung <= STREUUNG_GRENZE && cdStreuung <= STREUUNG_GRENZE;
        boolean residuenOk = !(RESIDUUM_GRENZE > 0)
                || (!Double.isNaN(residuumMax) && residuumMax <= RESIDUUM_GRENZE);
        ergebnis.setze("konvergiert", (!notbremse && ruhig && residuenOk) ? "ja" : "nein");
        if (Math.abs(clMittel) < CL_BETRAG_MIN || Math.abs(clMittel) > CL_BETRAG_MAX) {
            throw new IllegalStateException(String.format(Locale.ROOT,
                    "Cl = %.4g ist unplausibel - Einheiten beim STEP-Import pruefen "
                    + "(Millimeter?)", clMittel));
        }
        if (ketten != null) {
            schritt("10/12 Konfigurationen auslesen");
            for (Kette k : ketten) {
                String p = "konfig_" + k.nummer + "_";
                ergebnis.setze(p + "winkel_grad", k.winkel);
                ergebnis.setze(p + "nase_ueber_strasse_mm", k.naseMm);
                ergebnis.setze(p + "tiefster_punkt_mm", k.tiefsterGemessenMm);
                if (k.istMaster()) {
                    ergebnis.setze(p + "status", "ok");
                    ergebnis.setze(p + "abtrieb", -clMittel);
                    ergebnis.setze(p + "widerstand", cdMittel);
                    ergebnis.setze(p + "cl", clMittel);
                    ergebnis.setze(p + "cd", cdMittel);
                    ergebnis.setze(p + "cl_streuung", clStreuung);
                    ergebnis.setze(p + "cd_streuung", cdStreuung);
                    ergebnis.setze(p + "cp_min", cpMin);
                    ergebnis.setze(p + "yplus_max", yplus);
                    if (!Double.isNaN(rueck)) {
                        ergebnis.setze(p + "rueckstroemung", rueck);
                    }
                    ergebnis.setze(p + "stationaer", ruhig ? "ja" : "nein");
                    ergebnis.setze(p + "konvergiert", (!notbremse && ruhig) ? "ja" : "nein");
                    continue;
                }
                try {
                    konfigurationAuslesen(k, ordner, ergebnis, p, notbremse);
                } catch (Exception fehler) {
                    // Ein Winkel, der scheitert, kostet nicht die ganze Variante.
                    String text = fehler.getClass().getSimpleName()
                            + (fehler.getMessage() == null ? "" : ": " + fehler.getMessage());
                    ergebnis.setze(p + "status", "fehler");
                    ergebnis.setze(p + "grund", text.replace('\n', ' '));
                    melde("WARNUNG " + k.name() + " ohne Ergebnis: " + text);
                }
            }
            ergebnis.setze("sweep_konfigurationen", ketten.size());
            if (neueBasis) {
                kontrolleNullGrad(ergebnis, -clMittel, cdMittel);
            }
        }
        // [V16] Seit 13.11.2026 kein Fehler mehr: Die Mittelwerte zaehlen,
        // die Schleife behandelt die Schwankung als Nebenbedingung (der Kandidat
        // steht hinter allen ruhigen). Dazu "stationaer = nein".
        ergebnis.setze("stationaer", ruhig ? "ja" : "nein");
        if (!ruhig) {
            melde(String.format(Locale.ROOT,
                    "WARNUNG Stroemung nicht zur Ruhe gekommen: Cl schwankt um %.1f %%, "
                    + "Cd um %.1f %% (Grenze %.0f %%) - Mittelwerte gelten, Schleife wertet ab",
                    100 * clStreuung, 100 * cdStreuung, 100 * STREUUNG_GRENZE));
        }

        // ---- 11 ------------------------------------------------------------
        // Bilder sind schoen, aber nicht wichtig: Ein Fehler hier kostet den
        // Kandidaten nicht.
        schritt("11/12 Bilder");
        if (winkelBilderAblegen(ordner) > 0) {
            bilderAblegen(ordner, true);      // [V22] nur noch die Netz-Szene
        } else {
            bilderAblegen(ordner, false);     // Sicherheit: Bilder der Vorlage wie bis V21
        }
        netzBilderAblegen(ordner, uebersicht);
        if (speichern) {
            simSpeichern(ordner);
        }

        // ---- 12 ------------------------------------------------------------
        schritt("12/12 Ergebnis");
        ergebnis.ok();
    }

    // =======================================================================
    // [V17] Anstellwinkel-Sweep: Konfigurationen in eigenen Regionen
    // =======================================================================

    /** "Transform_Master" -> "Transform"; Namen ohne die Endung bleiben, wie sie sind. */
    static String stamm(String name) {
        return name.endsWith(ENDUNG_MASTER)
                ? name.substring(0, name.length() - ENDUNG_MASTER.length()) : name;
    }

    /** Eine Konfiguration des Sweeps und die Kette der Basis-Sim, die sie rechnet. */
    static final class Kette {
        final int nummer;
        final double winkel, drehungZ, naseMm, tiefsterMm;
        /** "" = Master-Kette (0 Grad), sonst "_AOA_1", "_AOA_2", ... */
        final String zusatz;
        double tiefsterGemessenMm = Double.NaN;

        Kette(int nummer, double winkel, double drehungZ, double naseMm, double tiefsterMm,
              String zusatz) {
            this.nummer = nummer;
            this.winkel = winkel;
            this.drehungZ = drehungZ;
            this.naseMm = naseMm;
            this.tiefsterMm = tiefsterMm;
            this.zusatz = zusatz;
        }

        boolean istMaster() { return zusatz.isEmpty(); }
        String region() { return istMaster() ? REGION : REGION_KETTE + zusatz; }
        // Die Namen der Kopien: der Name der Vorlage ohne "_Master", dann der
        // Zusatz. Alte Basis: Transform -> Transform_AOA_1; neue Basis:
        // Transform_Master -> Transform_AOA_01.
        String operation(String stammName) { return stammName + zusatz; }
        String transform() { return istMaster() ? OPERATION_TRANSFORM : stamm(OPERATION_TRANSFORM) + zusatz; }
        String subtract() { return istMaster() ? OPERATION_SUBTRACT : stamm(OPERATION_SUBTRACT) + zusatz; }
        String report(String basis) { return istMaster() ? basis : stamm(basis) + zusatz; }
        String[] plot(String basis, String[] master) {
            return istMaster() ? master
                    : new String[] {stamm(basis) + zusatz + " Monitor Plot",
                                    stamm(basis) + zusatz + " Monitor"};
        }
        /** y+-Report: in der Basis vom 12.11. hiess der von AOA_1 "YPlus Max copy". */
        String[] yplus() {
            return zusatz.equals(KETTE_ZUSATZ + "1")
                    ? new String[] {REPORT_YPLUS + zusatz, REPORT_YPLUS + " copy"}
                    : new String[] {stamm(REPORT_YPLUS) + zusatz};
        }
        String name() {
            return String.format(Locale.ROOT, "%+.2f Grad (%s)", winkel,
                    istMaster() ? "Master" : zusatz.substring(1));
        }
    }

    /**
     * Den Sweep aus der Uebersicht lesen (schreibt das Python-Werkzeug,
     * schleife.sweep_fuer_uebersicht). Ohne "sweep_anzahl": null, wie bisher.
     * 0 Grad rechnet die Master-Kette, die anderen Winkel der Reihe nach
     * AOA_1, AOA_2, ...
     */
    private List<Kette> sweepLesen(Map<String, String> u, double naseMaster) {
        String anzahlText = u.get("sweep_anzahl");
        if (anzahlText == null || anzahlText.trim().isEmpty()) {
            return null;
        }
        int n;
        try {
            n = Integer.parseInt(anzahlText.trim());
        } catch (NumberFormatException fehler) {
            throw new IllegalStateException("sweep_anzahl = '" + anzahlText + "' ist keine Zahl");
        }
        double[] winkel = Uebergabe.liste(u, "sweep_winkel_grad", n);
        double[] drehung = Uebergabe.liste(u, "sweep_drehung_z_grad", n);
        double[] nase = Uebergabe.liste(u, "sweep_nase_mm", n);
        double[] tiefster = Uebergabe.liste(u, "sweep_tiefster_mm", n);
        List<Kette> liste = new ArrayList<Kette>();
        if (neueBasis) {
            // [V18] Neue Basis: die Master-Kette ist nur Vorlage. Jeder Winkel,
            // auch 0 Grad, bekommt eine eigene Kopie _AOA_01, _AOA_02, ...
            if (n < 1 || n > 99) {
                throw new IllegalStateException("sweep_anzahl = " + n + " - erlaubt sind 1 bis 99 Winkel");
            }
            for (int i = 0; i < n; i++) {
                if (Math.abs(winkel[i]) < 1e-9 && Math.abs(nase[i] - naseMaster) > 0.01) {
                    throw new IllegalStateException(String.format(Locale.ROOT,
                            "Sweep: Nasenhoehe bei 0 Grad %.3f mm, nase_ueber_strasse_mm %.3f mm - "
                            + "Uebersicht passt nicht zusammen", nase[i], naseMaster));
                }
                liste.add(new Kette(i + 1, winkel[i], drehung[i], nase[i], tiefster[i],
                        String.format(Locale.ROOT, "%s%02d", KETTE_ZUSATZ, i + 1)));
            }
            return liste;
        }
        boolean master = false;
        int weitere = 0;
        for (int i = 0; i < n; i++) {
            String zusatz;
            if (!master && Math.abs(winkel[i]) < 1e-9) {
                zusatz = "";
                master = true;
                if (Math.abs(nase[i] - naseMaster) > 0.01) {
                    throw new IllegalStateException(String.format(Locale.ROOT,
                            "Sweep: Nasenhoehe bei 0 Grad %.3f mm, nase_ueber_strasse_mm %.3f mm - "
                            + "Uebersicht passt nicht zusammen", nase[i], naseMaster));
                }
            } else {
                weitere++;
                zusatz = KETTE_ZUSATZ + weitere;
            }
            liste.add(new Kette(i + 1, winkel[i], drehung[i], nase[i], tiefster[i], zusatz));
        }
        if (!master) {
            throw new IllegalStateException("Sweep ohne 0 Grad - 0 Grad rechnet die Master-Kette, "
                    + "er muss in sweep_winkel_grad stehen");
        }
        return liste;
    }

    /**
     * Gibt es fuer jeden Winkel ausser 0 Grad die ganze Kette? Und messen
     * ihre Cl/Cd-Reports richtig (wie basisPruefen fuer die Master-Kette)?
     * Fehlt etwas, wird alles Fehlende auf einmal gemeldet.
     */
    private void kettenPruefen() {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        List<String> fehlt = new ArrayList<String>();
        for (Kette k : ketten) {
            if (k.istMaster()) {
                continue;
            }
            for (String op : new String[] {k.transform(), k.subtract()}) {
                if (operation(ops, op) == null) {
                    fehlt.add("Operation " + op);
                }
            }
            if (!regionDa(k.region())) {
                fehlt.add("Region " + k.region());
            }
            for (String r : new String[] {k.report(REPORT_CL), k.report(REPORT_CD)}) {
                if (!reportDa(r)) {
                    fehlt.add("Report " + r);
                }
            }
        }
        if (!fehlt.isEmpty()) {
            throw new IllegalStateException("Die Basis-Sim hat nicht genug Winkel-Ketten fuer "
                    + ketten.size() + " Winkel - es fehlen " + fehlt + ". Je Winkel ausser 0 Grad "
                    + "braucht es eine Kette wie AOA_1 (Zusatz _AOA_1, _AOA_2, ...)");
        }
        ForceCoefficientReport masterCl = (ForceCoefficientReport)
                sim.getReportManager().getReport(REPORT_CL);
        double v = masterCl.getReferenceVelocity().getSIValue();
        double rho = masterCl.getReferenceDensity().getSIValue();
        double a = masterCl.getReferenceArea().getSIValue();
        for (Kette k : ketten) {
            if (k.istMaster()) {
                continue;
            }
            Region r = region(k.region());
            TransformPartsOperation tr = (TransformPartsOperation) operation(ops, k.transform());
            if (!tr.getCreateNewOutputParts()) {
                throw new IllegalStateException(k.transform() + " erzeugt keine neuen Teile - sie "
                        + "wuerde das Profil der Master-Kette selbst drehen ('Create New Output "
                        + "Parts' einschalten)");
            }
            for (String name : new String[] {k.report(REPORT_CL), k.report(REPORT_CD)}) {
                ForceCoefficientReport f = kraftReport(name,
                        name.equals(k.report(REPORT_CL)) ? new double[] {0, 1, 0} : new double[] {1, 0, 0}, r);
                bezugGleich("Referenzgeschwindigkeit", "Report " + name,
                        f.getReferenceVelocity().getSIValue(), v, "m/s");
                bezugGleich("Referenzdichte", "Report " + name,
                        f.getReferenceDensity().getSIValue(), rho, "kg/m^3");
                bezugGleich("Referenzflaeche", "Report " + name,
                        f.getReferenceArea().getSIValue(), a, "m^2");
            }
        }
        int anzahl = 0;
        for (Kette k : ketten) {
            anzahl += k.istMaster() ? 0 : 1;
        }
        melde("Winkel-Ketten vorhanden und geprueft: " + anzahl);
    }

    // -----------------------------------------------------------------------
    // [V18] Die Master-Kette je Winkel kopieren (neue Basis-Sim)
    // -----------------------------------------------------------------------

    /**
     * [V18] Fuer jeden Winkel eine Kopie der Master-Kette anlegen. Das
     * geschieht gleich nach dem Laden der Basis, noch bevor der Fluegel
     * importiert ist: Die Kopien werden nicht von Hand verdrahtet, sondern
     * bekommen NAMENSABFRAGEN - sobald beim Vernetzen die gedrehten Teile
     * entstehen, findet jede Kopie ihre eigenen:
     *
     *   Transform_AOA_01  nimmt  Airfoil_Master* und Refinement* der Vorlage
     *                     (nichts mit _AOA_ im Namen), erzeugt NEUE Teile
     *                     "<Teil>_Transform_AOA_01" und dreht sie
     *   Offset_AOA_01     nimmt  "enthaelt Transform_AOA_01, aber nicht Refinement"
     *   Subtract_AOA_01   nimmt  Farfield + dieselben gedrehten Profilteile
     *   Badge_AOA_01,
     *   Mesh_AOA_01       nehmen "enthaelt Subtract_AOA_01"
     *     Netz-Regeln:    Flaechen-Regeln mit fester Auswahl (Windtunnel, Boden)
     *                     waehlen dieselben Flaechennamen im eigenen Teil;
     *                     Volumen-Regeln (Refinement_1, _2) waehlen die
     *                     gedrehten Bloecke und den eigenen Offset
     *   Region Fluid_AOA_01  nimmt "enthaelt Subtract_AOA_01"; ihre Raender
     *                     bekommen dieselben Abfragen wie die von Fluid_Master
     *   Reports           Cl_, Cd_, CpMin_, YPlusMax_AOA_01 messen am Rand
     *                     Airfoil der neuen Region; Cl und Cd bekommen Monitor,
     *                     Plot und ein eigenes Abbruchkriterium
     *
     * Dieselbe Verdrahtung hatte Laurenz in seiner Kette AOA_1 von Hand
     * angelegt (ausgelesen aus der Basis vom 14.11.2026). Die Abfragen der
     * Vorlage selbst werden so eingegrenzt, dass sie die Kopien nicht
     * miterfassen (sonst wuerde z. B. die Netz-Regel Refinement_1 der
     * Vorlage auch an den gedrehten Bloecken verfeinern).
     */
    private void kettenAnlegen() {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        Region masterRegion = region();
        MeshOperation[] vorlagen = new MeshOperation[KETTE_OPERATIONEN.length];
        for (int i = 0; i < KETTE_OPERATIONEN.length; i++) {
            vorlagen[i] = operation(ops, KETTE_OPERATIONEN[i] + ENDUNG_MASTER);
            if (vorlagen[i] == null) {
                throw new IllegalStateException("Operation '" + KETTE_OPERATIONEN[i] + ENDUNG_MASTER
                        + "' fehlt in der Basis-Sim - sie ist die Vorlage fuer die Winkel-Ketten");
            }
        }
        if (!(vorlagen[4] instanceof AutoMeshOperation)) {
            throw new IllegalStateException("'" + vorlagen[4].getPresentationName()
                    + "' ist keine Vernetzung (Automated Mesh)");
        }
        AutoMeshOperation masterNetz = (AutoMeshOperation) vorlagen[4];
        offsetTeile = new ArrayList<String>();
        for (GeometryPart teil : vorlagen[1].getOutputParts().getObjects()) {
            offsetTeile.add(teil.getPresentationName());
        }
        // Was die Netz-Regeln der Vorlage JETZT auswaehlen - merken, bevor es Kopien gibt.
        regelInhalt = new LinkedHashMap<String, List<String>>();
        for (CustomMeshControl regel : masterNetz.getCustomMeshControls().getObjects()) {
            List<String> namen = new ArrayList<String>();
            for (Object o : regel.getGeometryObjects().getObjects()) {
                if (o instanceof NamedObject) {
                    namen.add(((NamedObject) o).getPresentationName());
                }
            }
            regelInhalt.put(regel.getPresentationName(), namen);
        }
        masterEingrenzen(vorlagen, masterNetz);

        for (Kette k : ketten) {
            // ---- die fuenf Operationen
            MeshOperation[] kopien = new MeshOperation[vorlagen.length];
            for (int i = 0; i < vorlagen.length; i++) {
                String name = k.operation(KETTE_OPERATIONEN[i]);
                if (operation(ops, name) != null) {
                    throw new IllegalStateException("Operation '" + name + "' gibt es schon - die "
                            + "Basis-Sim soll nur die Vorlage (" + ENDUNG_MASTER + ") enthalten");
                }
                kopien[i] = operationKopieren(ops, vorlagen[i], name);
            }
            TransformPartsOperation transform = (TransformPartsOperation) kopien[0];
            transform.setCreateNewOutputParts(true);
            transform.getInputGeometryObjects().setQuery(abfrage(und(
                    oder(enthaelt(PART_PROFIL), enthaelt(PART_VERFEINERUNG)), ohne(KETTE_ZUSATZ))));
            QueryPredicate profilKopien = und(enthaelt(k.transform()), ohne(PART_VERFEINERUNG));
            kopien[1].getInputGeometryObjects().setQuery(abfrage(profilKopien));
            kopien[2].getInputGeometryObjects().setQuery(
                    abfrage(oder(enthaelt(PART_FARFIELD), profilKopien)));
            Query nurSubtract = abfrage(enthaelt(k.subtract()));
            kopien[3].getInputGeometryObjects().setQuery(nurSubtract);
            kopien[4].getInputGeometryObjects().setQuery(nurSubtract);
            // Die Namen der Ausgabe-Teile sind nur fuer die ersten Abfragen und
            // fuers Auge wichtig - spaeter traegt das Makro die Teile selbst ein.
            for (int i : new int[] {1, 2}) {
                try {
                    ausgabeBenennen(kopien[i], k.operation(KETTE_OPERATIONEN[i]));
                } catch (RuntimeException nurName) {
                    melde("Hinweis: " + nurName.getMessage());
                }
            }
            int regeln = netzRegelnUmhaengen((AutoMeshOperation) kopien[4], k);

            // ---- die Region mit ihren Raendern
            Region region = sim.getRepresentationManager().duplicateRegion(masterRegion);
            region.setPresentationName(k.region());
            region.getPartGroup().setQuery(nurSubtract);
            for (Boundary rand : region.getBoundaryManager().getBoundaries()) {
                Query wieVorlage = null;
                try {
                    wieVorlage = masterRegion.getBoundaryManager()
                            .getBoundary(rand.getPresentationName()).getPartSurfaceGroup().getQuery();
                } catch (Exception keineAbfrage) {
                    wieVorlage = null;
                }
                // Die Abfrage eines Randes sucht nur in den Teilen SEINER Region.
                rand.getPartSurfaceGroup().setQuery(wieVorlage != null ? wieVorlage
                        : abfrage(enthaelt(rand.getPresentationName())));
            }
            Boundary airfoil = region.getBoundaryManager().getBoundary(RAND_AIRFOIL);

            // ---- Reports; fuer Cl und Cd auch Monitor, Plot und Abbruchkriterium
            int kriterien = 0;
            for (String name : new String[] {REPORT_CL, REPORT_CD, REPORT_CPMIN, REPORT_YPLUS}) {
                if (!reportDa(name)) {
                    if (name.equals(REPORT_CL) || name.equals(REPORT_CD)) {
                        throw new IllegalStateException("Report '" + name + "' fehlt in der Basis-Sim");
                    }
                    continue;
                }
                Report vorlage = sim.getReportManager().getReport(name);
                if (name.equals(REPORT_CL) || name.equals(REPORT_CD)) {
                    Report kopie = reportKopieren(vorlage, k.report(name), airfoil);
                    kriterien += monitorPlotKriterium(vorlage, kopie);
                    continue;
                }
                // Cp min und y+ sind Zusatzwerte - scheitert ihre Kopie, geht es ohne sie weiter.
                try {
                    reportKopieren(vorlage, k.report(name), airfoil);
                } catch (RuntimeException nurZusatz) {
                    melde("Hinweis: Report " + k.report(name) + " nicht angelegt (" + nurZusatz.getMessage() + ")");
                }
            }
            // ---- im Baum sortieren (nur Ordnung - ein Fehler hier ist egal)
            try {
                // groupObjects legt den Ordner selbst an (mit createGroup davor gab es
                // im ersten echten Lauf zwei: "AOA_01" leer und "AOA_01 2" mit Inhalt).
                String ordnerName = k.zusatz.substring(1);
                ops.getGroupsManager().groupObjects(ordnerName,
                        new ArrayList<ClientServerObject>(Arrays.<ClientServerObject>asList(kopien)));
            } catch (Exception nurOrdnung) {
                melde("Hinweis: Operationen von " + k.name() + " nicht in einen Ordner sortiert ("
                        + nurOrdnung.getMessage() + ")");
            }
            melde(String.format(Locale.ROOT, "%s angelegt: %d Operationen, Region %s, %d Netz-Regel(n) "
                    + "umgehaengt, %d Abbruchkriterien", k.name(), kopien.length, k.region(),
                    regeln, kriterien));
        }
    }

    /**
     * [V18] Ins Protokoll schreiben, woran jede Operation, Netz-Regel,
     * Region und jeder Rand am Ende haengt - Vorlage und Kopien. So laesst
     * sich die Verdrahtung in star.log nachlesen, ohne die Simulation zu
     * oeffnen. Nur Protokoll: ein Fehler hier aendert nichts.
     */
    private void verdrahtungMelden() {
        verdrahtungGemeldet = true;
        try {
            melde("Verdrahtung (Operation <- Eingaenge -> Ausgabe-Teile):");
            for (MeshOperation op : sim.get(MeshOperationManager.class).getObjects()) {
                melde("  " + op.getPresentationName() + " <- " + namenVon(op.getInputGeometryObjects().getObjects())
                        + " -> " + namenVon(op.getOutputParts().getObjects()));
                if (op instanceof AutoMeshOperation) {
                    for (CustomMeshControl regel : ((AutoMeshOperation) op).getCustomMeshControls().getObjects()) {
                        melde("    Regel " + regel.getPresentationName() + " <- "
                                + namenVon(regel.getGeometryObjects().getObjects()) + regelBeschreiben(regel));
                    }
                }
            }
            for (Region region : sim.getRegionManager().getRegions()) {
                melde("  Region " + region.getPresentationName() + " <- "
                        + namenVon(region.getPartGroup().getObjects()));
                for (Boundary rand : region.getBoundaryManager().getBoundaries()) {
                    melde("    Rand " + rand.getPresentationName() + " <- "
                            + namenVon(rand.getPartSurfaceGroup().getObjects()));
                }
            }
            if (ketten != null) {
                for (Kette k : ketten) {
                    for (String name : new String[] {REPORT_CL, REPORT_CD}) {
                        if (reportDa(k.report(name))) {
                            Report r = sim.getReportManager().getReport(k.report(name));
                            if (r instanceof ForceCoefficientReport) {
                                List<String> wo = new ArrayList<String>();
                                for (NamedObject o : ((ForceCoefficientReport) r).getParts().getObjects()) {
                                    wo.add(o instanceof Boundary
                                            ? ((Boundary) o).getRegion().getPresentationName() + "/"
                                                + o.getPresentationName()
                                            : o.getPresentationName());
                                }
                                melde("  Report " + r.getPresentationName() + " <- " + wo);
                            }
                        }
                    }
                }
            }
        } catch (RuntimeException nurProtokoll) {
            melde("Hinweis: Verdrahtung nicht vollstaendig lesbar (" + nurProtokoll.getMessage() + ")");
        }
    }

    private static String namenVon(Collection<?> objekte) {
        List<String> n = new ArrayList<String>();
        for (Object o : objekte) {
            n.add(o instanceof NamedObject ? ((NamedObject) o).getPresentationName() : String.valueOf(o));
        }
        java.util.Collections.sort(n);
        return n.toString();
    }

    /**
     * [V18] Eine Operation kopieren - so, wie Star-CCM+ es bei "Copy/Paste"
     * im Baum selbst tut (Aufnahme vom 15.11.2026): leere Operation
     * derselben Art anlegen, dann die Eigenschaften der Vorlage uebernehmen.
     * Dabei kommen auch die Namensabfragen und alle Netz-Regeln mit.
     */
    private MeshOperation operationKopieren(MeshOperationManager ops, MeshOperation vorlage, String name) {
        MeshOperation kopie = ops.createCopyOfMeshOperation(vorlage.getClass().getName(), name);
        if (kopie == null) {
            kopie = operation(ops, name);
        }
        if (kopie == null) {
            throw new IllegalStateException("Kopie von '" + vorlage.getPresentationName()
                    + "' liess sich nicht anlegen");
        }
        kopie.copyProperties(vorlage);
        kopie.setPresentationName(name);
        return kopie;
    }

    /** [V18] Der Ausgabe-Teil einer Operation soll heissen wie die Operation. */
    private void ausgabeBenennen(MeshOperation op, String name) {
        List<GeometryPart> teile = new ArrayList<GeometryPart>(op.getOutputParts().getObjects());
        if (teile.size() != 1) {
            throw new IllegalStateException("'" + op.getPresentationName() + "' hat " + teile.size()
                    + " Ausgabe-Teile statt einem - die Abfrage 'enthaelt " + name + "' braucht genau einen");
        }
        if (!teile.get(0).getPresentationName().equals(name)) {
            teile.get(0).setPresentationName(name);
        }
    }

    /**
     * [V18] Die Abfragen der Vorlage eingrenzen, damit sie die Kopien nicht
     * miterfassen: Transform_Master und Offset_Master nehmen nur Teile ohne
     * "_AOA_" im Namen, ebenso die Volumen-Regeln der Vernetzung, die mit
     * dem Fluegel wandernde Teile auswaehlen.
     */
    private void masterEingrenzen(MeshOperation[] vorlagen, AutoMeshOperation masterNetz) {
        vorlagen[0].getInputGeometryObjects().setQuery(abfrage(und(
                oder(enthaelt(PART_PROFIL), enthaelt(PART_VERFEINERUNG)), ohne(KETTE_ZUSATZ))));
        vorlagen[1].getInputGeometryObjects().setQuery(abfrage(und(enthaelt(PART_PROFIL), ohne(KETTE_ZUSATZ))));
        for (CustomMeshControl regel : masterNetz.getCustomMeshControls().getObjects()) {
            if (!(regel instanceof VolumeCustomMeshControl)) {
                continue;
            }
            List<String> namen = regelInhalt.get(regel.getPresentationName());
            if (!wandertMit(namen, offsetTeile)) {
                continue;
            }
            List<QueryPredicate> eines = new ArrayList<QueryPredicate>();
            for (String n : namen) {
                eines.add(enthaelt(n));
            }
            regel.getGeometryObjects().setQuery(abfrage(und(oder(eines), ohne(KETTE_ZUSATZ))));
        }
    }

    /** Waehlt eine Regel Teile aus, die mit dem Fluegel wandern (Refinement*, Offset)? */
    private static boolean wandertMit(List<String> namen, List<String> offsetTeile) {
        if (namen == null) {
            return false;
        }
        for (String n : namen) {
            if (n.startsWith(PART_VERFEINERUNG) || offsetTeile.contains(n)) {
                return true;
            }
        }
        return false;
    }

    /**
     * [V18] Die Netz-Regeln einer kopierten Vernetzung auf die Teile ihrer
     * Kette umhaengen. Rueckgabe: wie viele Regeln eine neue Abfrage bekamen.
     *  - Flaechen-Regel mit Inhalt (Windtunnel, Boden): waehlt in der Vorlage
     *    Flaechen des Teils "Subtract" - die Kopie waehlt die Flaechen mit
     *    denselben Namen. Eine Flaechen-Regel sucht nur in den Teilen, die
     *    ihre Vernetzung vernetzt; derselbe Name trifft also die eigene Flaeche.
     *  - Flaechen-Regel ohne Inhalt (Airfoil in der leeren Basis): behaelt
     *    ihre Abfrage; das Makro ordnet das Profil nach dem Vernetzen zu.
     *  - Volumen-Regel mit wandernden Teilen (Refinement_1: Block + Offset):
     *    waehlt die gedrehten Bloecke "<Block>_Transform_AOA_01" und den
     *    Offset der eigenen Kette. Volumen-Regeln suchen in ALLEN Teilen -
     *    ohne das wuerde jede Kette auch an den Bloecken der anderen verfeinern.
     *  - Volumen-Regel mit festen Teilen (VC_Fluegel, VC_Nachlauf): bleibt.
     */
    private int netzRegelnUmhaengen(AutoMeshOperation netz, Kette k) {
        int umgehaengt = 0;
        for (CustomMeshControl regel : netz.getCustomMeshControls().getObjects()) {
            List<String> namen = regelInhalt.get(regel.getPresentationName());
            if (namen == null || namen.isEmpty()) {
                continue;
            }
            List<QueryPredicate> eines = new ArrayList<QueryPredicate>();
            if (regel instanceof VolumeCustomMeshControl) {
                if (!wandertMit(namen, offsetTeile)) {
                    continue;
                }
                for (String n : namen) {
                    if (offsetTeile.contains(n)) {
                        eines.add(enthaelt(k.operation(KETTE_OPERATIONEN[1])));
                    } else if (n.startsWith(PART_VERFEINERUNG)) {
                        eines.add(enthaelt(n + "_" + k.transform()));
                    } else {
                        eines.add(enthaelt(n));
                    }
                }
            } else {
                for (String n : namen) {
                    eines.add(enthaelt(n));
                }
            }
            regel.getGeometryObjects().setQuery(abfrage(oder(eines)));
            umgehaengt++;
        }
        return umgehaengt;
    }

    /**
     * [V18] Einen Report kopieren und am Rand "Airfoil" der neuen Region
     * messen lassen (die Kopie zeigt sonst noch auf den Rand der Vorlage).
     */
    private Report reportKopieren(Report vorlage, String name, Boundary airfoil) {
        if (reportDa(name)) {
            throw new IllegalStateException("Report '" + name + "' gibt es schon");
        }
        Report kopie = sim.getReportManager().createReport(vorlage.getClass());
        kopie.copyProperties(vorlage);
        kopie.setPresentationName(name);
        List<Boundary> nur = new ArrayList<Boundary>();
        nur.add(airfoil);
        if (kopie instanceof ForceCoefficientReport) {
            ((ForceCoefficientReport) kopie).getParts().setQuery(null);
            ((ForceCoefficientReport) kopie).getParts().setObjects(nur);
        } else if (kopie instanceof MinMaxReportBase) {
            ((MinMaxReportBase) kopie).getParts().setQuery(null);
            ((MinMaxReportBase) kopie).getParts().setObjects(nur);
        } else {
            throw new IllegalStateException("Report '" + vorlage.getPresentationName() + "' ist von einer "
                    + "Art, die das Makro nicht kopieren kann (" + vorlage.getClass().getSimpleName() + ")");
        }
        return kopie;
    }

    /**
     * [V18] Zum kopierten Report einen Monitor und einen Plot anlegen (aus
     * dem Plot wird spaeter der Verlauf gelesen) und jedes Abbruchkriterium,
     * das am Monitor der Vorlage haengt, fuer den neuen Monitor kopieren.
     * Rueckgabe: Anzahl der kopierten Kriterien.
     */
    private int monitorPlotKriterium(Report vorlage, Report kopie) {
        ReportMonitor monitor = kopie.createMonitor();
        monitor.setPresentationName(kopie.getPresentationName() + " Monitor");
        List<Monitor> einer = new ArrayList<Monitor>();
        einer.add(monitor);
        sim.getPlotManager().createMonitorPlot(einer, monitor.getPresentationName() + " Plot");
        int kopiert = 0;
        SolverStoppingCriterionManager kriterien = sim.getSolverStoppingCriterionManager();
        for (SolverStoppingCriterion k : new ArrayList<SolverStoppingCriterion>(kriterien.getObjects())) {
            if (!(k instanceof MonitorIterationStoppingCriterion)) {
                continue;
            }
            Monitor m = ((MonitorIterationStoppingCriterion) k).getMonitor();
            if (!(m instanceof ReportMonitor) || !vorlage.equals(((ReportMonitor) m).getReport())) {
                continue;
            }
            MonitorIterationStoppingCriterion neu = kriterien.createIterationStoppingCriterion(monitor);
            neu.copyProperties(k);
            neu.setMonitor(monitor);
            neu.setPresentationName(monitor.getPresentationName() + " Criterion");
            kopiert++;
        }
        return kopiert;
    }

    // Namensabfragen, wie man sie in Star-CCM+ im Auswahlfenster mit dem
    // Trichter anlegt.
    private static QueryPredicate enthaelt(String text) {
        return new NamePredicate(NameOperator.Contains, text);
    }

    private static QueryPredicate ohne(String text) {
        return new NamePredicate(NameOperator.DoesNotContain, text);
    }

    private static QueryPredicate und(QueryPredicate a, QueryPredicate b) {
        return new CompoundPredicate(CompoundOperator.And, Arrays.<QueryPredicate>asList(a, b));
    }

    private static QueryPredicate oder(QueryPredicate a, QueryPredicate b) {
        return new CompoundPredicate(CompoundOperator.Or, Arrays.<QueryPredicate>asList(a, b));
    }

    private static QueryPredicate oder(List<QueryPredicate> eines) {
        return eines.size() == 1 ? eines.get(0) : new CompoundPredicate(CompoundOperator.Or, eines);
    }

    private static Query abfrage(QueryPredicate bedingung) {
        return new Query(bedingung, Query.STANDARD_MODIFIERS);
    }

    /**
     * Drehung und Hoehe einer Kette setzen. Ihr Transform nimmt die Teile
     * der Master-Kette, die schon auf 0 Grad und nase_ueber_strasse stehen,
     * erzeugt Kopien, dreht sie um die Nase des Hauptelements (x der
     * Master-Verschiebung, y = Nasenhoehe) und schiebt sie auf die
     * Nasenhoehe dieses Winkels. Eine Drehung und eine Verschiebung gelten,
     * weitere Steuerungen werden abgeschaltet; fehlende werden angelegt.
     */
    private void drehungSetzen(Kette k, double xMeter, double naseMasterMm) {
        TransformPartsOperation op = (TransformPartsOperation)
                operation(sim.get(MeshOperationManager.class), k.transform());
        RotationControl dreh = null;
        TranslationControl schub = null;
        for (TransformControl t : op.getTransforms().getObjects()) {
            if (dreh == null && t instanceof RotationControl) {
                dreh = (RotationControl) t;
            } else if (schub == null && t instanceof TranslationControl) {
                schub = (TranslationControl) t;
            } else {
                t.setEnableTransform(false);
            }
        }
        if (dreh == null) {
            dreh = op.getTransforms().createRotationControl();
        }
        if (schub == null) {
            schub = op.getTransforms().createTranslationControl();
        }
        dreh.setEnableTransform(true);
        schub.setEnableTransform(true);
        Units meter = sim.getUnitsManager().getObject("m");
        Units grad = sim.getUnitsManager().getObject("deg");
        double dy = (k.naseMm - naseMasterMm) / 1000.0;
        // Wird erst verschoben und dann gedreht, steht die Nase beim Drehen
        // schon auf der neuen Hoehe.
        double drehY = naseMasterMm / 1000.0 + (schub.getIndex() < dreh.getIndex() ? dy : 0.0);
        dreh.getOrigin().setCoordinate(meter, meter, meter,
                new DoubleVector(new double[] {xMeter, drehY, 0.0}));
        dreh.getAxisVector().setComponents(0.0, 0.0, 1.0);
        dreh.getAngle().setValueAndUnits(k.drehungZ, grad);
        schub.getTranslationVector().setCoordinate(meter, meter, meter,
                new DoubleVector(new double[] {0.0, dy, 0.0}));
        melde(String.format(Locale.ROOT, "%s: %s dreht %.3f Grad um z um (%.4f | %.4f) m, "
                + "schiebt %.2f mm - Nase %.2f mm", k.name(), k.transform(), k.drehungZ,
                xMeter, drehY, 1000.0 * dy, k.naseMm));
    }

    /**
     * Subtract der Kette: Farfield minus genau die gedrehten Profilkopien
     * aus ihrem Transform - nicht das Profil der Master-Kette (eine
     * Namensabfrage "enthaelt Airfoil" erfasst beide, Hinweis Phi). Rueckgabe
     * true, wenn sich etwas geaendert hat (dann neu vernetzen).
     */
    private boolean ketteEinhaengen(Kette k) {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        TransformPartsOperation tr = (TransformPartsOperation) operation(ops, k.transform());
        SubtractPartsOperation sub = (SubtractPartsOperation) operation(ops, k.subtract());
        List<GeometryPart> kopien = new ArrayList<GeometryPart>();
        for (GeometryPart p : tr.getOutputParts().getObjects()) {
            if (p.getPresentationName().startsWith(PART_PROFIL)) {
                kopien.add(p);
            }
        }
        if (kopien.isEmpty()) {
            throw new IllegalStateException(k.transform() + " hat keine Profilkopien erzeugt - "
                    + "nimmt die Operation die Teile '" + PART_PROFIL + "' (Namensabfrage)?");
        }
        GeometryPart farfield = sim.get(SimulationPartManager.class).getPart(PART_FARFIELD);
        List<GeometryPart> soll = new ArrayList<GeometryPart>();
        soll.add(farfield);
        soll.addAll(kopien);
        List<Object> ist = new ArrayList<Object>(sub.getInputGeometryObjects().getObjects());
        if (gleich(ist, soll)) {
            return false;
        }
        subtractEingaengeSetzen(sub, farfield, soll);
        melde(k.name() + ": " + k.subtract() + " = " + namen(soll));
        return true;
    }

    /**
     * [V18] Erste feste Verdrahtung einer kopierten Kette - nach dem ersten
     * Vernetzen, wenn ihr Transform die gedrehten Teile erzeugt hat.
     *
     * Im ersten echten Lauf (15.11.2026, Star-CCM+ 2606) haben die
     * Namensabfragen allein gereicht: Jede Kette fand ihre Teile schon im
     * ersten Durchgang, diese Methode hatte nichts zu aendern, und es wurde
     * nur EINMAL vernetzt. Sie bleibt als Kontrolle und doppelter Boden -
     * greift eine Abfrage einmal nicht (andere Version, andere Basis), traegt
     * das Makro hier die Teile fest ein, und es wird neu vernetzt:
     *   Offset_AOA_k          <- die gedrehten Profilteile
     *   Badge_, Mesh_AOA_k    <- der Ergebnis-Teil von Subtract_AOA_k
     *   Region Fluid_AOA_k    <- derselbe Teil
     *   Volumen-Regeln        <- die gedrehten Bloecke und der eigene Offset
     * (Subtract_AOA_k selbst setzt ketteEinhaengen.) Rueckgabe: true, wenn
     * sich etwas geaendert hat - dann wird noch einmal vernetzt.
     */
    private boolean ketteTeileSetzen(Kette k) {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        TransformPartsOperation transform = (TransformPartsOperation) operation(ops, k.transform());
        List<GeometryPart> gedreht = new ArrayList<GeometryPart>(transform.getOutputParts().getObjects());
        List<GeometryPart> profil = new ArrayList<GeometryPart>();
        for (GeometryPart teil : gedreht) {
            if (teil.getPresentationName().startsWith(PART_PROFIL)) {
                profil.add(teil);
            }
        }
        MeshOperation offset = operation(ops, k.operation(KETTE_OPERATIONEN[1]));
        boolean geaendert = eingaengeSetzen(offset, profil);
        List<GeometryPart> ergebnis = new ArrayList<GeometryPart>(
                operation(ops, k.subtract()).getOutputParts().getObjects());
        geaendert |= eingaengeSetzen(operation(ops, k.operation(KETTE_OPERATIONEN[3])), ergebnis);
        AutoMeshOperation netz = (AutoMeshOperation) operation(ops, k.operation(KETTE_OPERATIONEN[4]));
        geaendert |= eingaengeSetzen(netz, ergebnis);
        Region region = region(k.region());
        if (!gleich(region.getPartGroup().getObjects(), ergebnis)) {
            region.getPartGroup().setQuery(null);
            region.getPartGroup().setObjects(ergebnis);
            geaendert = true;
        }
        SimulationPartManager parts = sim.get(SimulationPartManager.class);
        for (CustomMeshControl regel : netz.getCustomMeshControls().getObjects()) {
            List<String> namen = regelInhalt.get(regel.getPresentationName());
            if (!(regel instanceof VolumeCustomMeshControl) || !wandertMit(namen, offsetTeile)) {
                continue;
            }
            List<GeometryPart> soll = new ArrayList<GeometryPart>();
            for (String n : namen) {
                if (offsetTeile.contains(n)) {
                    soll.addAll(offset.getOutputParts().getObjects());
                } else if (n.startsWith(PART_VERFEINERUNG)) {
                    GeometryPart block = null;
                    for (GeometryPart teil : gedreht) {
                        if (teil.getPresentationName().equals(n + "_" + k.transform())) {
                            block = teil;
                        }
                    }
                    if (block == null) {
                        throw new IllegalStateException(k.name() + ": " + k.transform() + " hat den Block '"
                                + n + "' nicht mitgedreht (erzeugt: " + namen(gedreht) + ") - die Netz-Regel '"
                                + regel.getPresentationName() + "' faende ihn nicht");
                    }
                    soll.add(block);
                } else {
                    soll.add(parts.getPart(n));
                }
            }
            if (!gleich(regel.getGeometryObjects().getObjects(), soll)) {
                regel.getGeometryObjects().setQuery(null);
                regel.getGeometryObjects().setObjects(soll);
                geaendert = true;
            }
        }
        if (geaendert) {
            melde(k.name() + ": Offset, Vernetzung, Region und Volumen-Regeln fest auf die Teile der Kette gesetzt");
        }
        return geaendert;
    }

    /** Die Eingaenge einer Operation fest setzen, wenn sie nicht schon so stehen. */
    private boolean eingaengeSetzen(MeshOperation op, List<GeometryPart> soll) {
        if (gleich(op.getInputGeometryObjects().getObjects(), soll)) {
            return false;
        }
        op.getInputGeometryObjects().setQuery(null);
        op.getInputGeometryObjects().setObjects(soll);
        return true;
    }

    /**
     * [V18] Zweite feste Verdrahtung - wenn Subtract_AOA_k mit den richtigen
     * Teilen gelaufen ist und sein Ergebnis-Teil die Flaechen hat:
     *   Raender Ground, Inlet, Top, Outlet  <- die Flaechen mit denselben
     *       Namen, die der Rand in Fluid_Master hat ("Farfield.Groud", ...)
     *   Flaechen-Regeln Windtunnel, Boden   <- ebenso, nach den Namen aus
     *       der Vorlage
     * (Rand und Regel "Airfoil" setzt ketteZuordnen.) Fehlt eine Flaeche,
     * bricht das Makro ab - sonst haette die Kette z. B. keinen Boden.
     */
    private boolean ketteFlaechenSetzen(Kette k) {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        Map<String, PartSurface> flaechen = new LinkedHashMap<String, PartSurface>();
        for (GeometryPart teil : operation(ops, k.subtract()).getOutputParts().getObjects()) {
            for (PartSurface f : teil.getPartSurfaces()) {
                flaechen.put(f.getPresentationName(), f);
            }
        }
        boolean geaendert = false;
        Region master = region();
        Region region = region(k.region());
        for (Boundary rand : region.getBoundaryManager().getBoundaries()) {
            String name = rand.getPresentationName();
            if (name.equals(RAND_AIRFOIL)) {
                continue;
            }
            List<String> namen = new ArrayList<String>();
            for (PartSurface f : master.getBoundaryManager().getBoundary(name).getPartSurfaceGroup().getObjects()) {
                namen.add(f.getPresentationName());
            }
            List<PartSurface> soll = flaechenNachNamen(flaechen, namen, k, "Rand " + name);
            if (soll.isEmpty()) {
                throw new IllegalStateException(k.name() + ": der Rand " + name + " von " + REGION
                        + " hat keine Flaechen - die Kopie wuesste nicht, welche sie nehmen soll");
            }
            if (!gleich(rand.getPartSurfaceGroup().getObjects(), soll)) {
                try {
                    rand.getPartSurfaceGroup().setQuery(null);
                } catch (Exception ohneAbfrage) {
                    // dann gab es keine
                }
                rand.getPartSurfaceGroup().setObjects(soll);
                geaendert = true;
            }
        }
        AutoMeshOperation netz = (AutoMeshOperation) operation(ops, k.operation(KETTE_OPERATIONEN[4]));
        for (CustomMeshControl regel : netz.getCustomMeshControls().getObjects()) {
            List<String> namen = regelInhalt.get(regel.getPresentationName());
            if (regel instanceof VolumeCustomMeshControl || namen == null || namen.isEmpty()
                    || regel.getPresentationName().equals(REGEL_PROFIL)) {
                continue;
            }
            List<PartSurface> soll = flaechenNachNamen(flaechen, namen, k,
                    "Netz-Regel " + regel.getPresentationName());
            if (!gleich(regel.getGeometryObjects().getObjects(), soll)) {
                regel.getGeometryObjects().setQuery(null);
                regel.getGeometryObjects().setObjects(soll);
                geaendert = true;
            }
        }
        if (geaendert) {
            melde(k.name() + ": Raender und Flaechen-Regeln fest auf die Flaechen von " + k.subtract() + " gesetzt");
        }
        return geaendert;
    }

    private List<PartSurface> flaechenNachNamen(Map<String, PartSurface> flaechen, List<String> namen,
                                                Kette k, String wofuer) {
        List<PartSurface> soll = new ArrayList<PartSurface>();
        for (String n : namen) {
            PartSurface f = flaechen.get(n);
            if (f == null) {
                throw new IllegalStateException(k.name() + ": " + wofuer + " braucht die Flaeche '" + n
                        + "', das Ergebnis von " + k.subtract() + " hat aber nur " + flaechen.keySet());
            }
            soll.add(f);
        }
        return soll;
    }

    /**
     * Wie profilZuordnen fuer die Master-Kette: Profilflaechen aus dem
     * Ergebnis von Subtract_AOA_k an den Rand "Airfoil" der Region und an
     * die Regel "Airfoil" der Vernetzung, die dieses Ergebnis vernetzt.
     */
    private boolean ketteZuordnen(Kette k) {
        MeshOperation sub = operation(sim.get(MeshOperationManager.class), k.subtract());
        List<PartSurface> profil = new ArrayList<PartSurface>();
        List<GeometryPart> ergebnisse = new ArrayList<GeometryPart>(sub.getOutputParts().getObjects());
        for (GeometryPart p : ergebnisse) {
            for (PartSurface f : p.getPartSurfaces()) {
                if (f.getPresentationName().startsWith(PART_PROFIL)) {
                    profil.add(f);
                }
            }
        }
        if (profil.isEmpty()) {
            throw new IllegalStateException(k.subtract() + " liefert keine Profilflaechen");
        }
        boolean geaendert = false;
        Boundary rand = region(k.region()).getBoundaryManager().getBoundary(RAND_AIRFOIL);
        if (!gleich(rand.getPartSurfaceGroup().getObjects(), profil)) {
            rand.getPartSurfaceGroup().setObjects(profil);
            geaendert = true;
        }
        List<CustomMeshControl> regeln = regelnFuer(ergebnisse);
        if (regeln.isEmpty()) {
            throw new IllegalStateException("keine Vernetzung mit Regel '" + REGEL_PROFIL
                    + "' vernetzt das Ergebnis von " + k.subtract());
        }
        for (CustomMeshControl regel : regeln) {
            if (!gleich(regel.getGeometryObjects().getObjects(), profil)) {
                regel.getGeometryObjects().setQuery(null);
                regel.getGeometryObjects().setObjects(profil);
                geaendert = true;
            }
        }
        melde(k.name() + ": Profil " + namen(profil) + " -> Rand " + RAND_AIRFOIL + " ("
                + k.region() + ") und " + regeln.size() + " Netz-Regel(n)");
        return geaendert;
    }

    /** Die Regeln REGEL_PROFIL aller Vernetzungen, die einen dieser Parts vernetzen. */
    private List<CustomMeshControl> regelnFuer(Collection<GeometryPart> parts) {
        List<CustomMeshControl> regeln = new ArrayList<CustomMeshControl>();
        for (MeshOperation op : sim.get(MeshOperationManager.class).getObjects()) {
            if (!(op instanceof AutoMeshOperation)) {
                continue;
            }
            boolean vernetzt = false;
            for (Object eingang : op.getInputGeometryObjects().getObjects()) {
                if (parts.contains(eingang)) {
                    vernetzt = true;
                }
            }
            if (!vernetzt) {
                continue;
            }
            for (CustomMeshControl regel : ((AutoMeshOperation) op).getCustomMeshControls().getObjects()) {
                if (regel.getPresentationName().equals(REGEL_PROFIL)) {
                    regeln.add(regel);
                }
            }
        }
        return regeln;
    }

    /**
     * [V18] Die Vorlage steht auf 0 Grad - genau wie die Kopie fuer 0 Grad.
     * Beide werden in derselben Rechnung gerechnet und muessen dasselbe
     * ergeben. Tun sie das, ist bewiesen, dass eine Kopie rechnet wie die
     * Vorlage (gleiches Netz, gleiche Raender, gleiche Einstroemung). Nur
     * Kontrolle: Eine Abweichung steht in ERGEBNIS.txt und im Protokoll,
     * bricht aber nichts ab.
     */
    private void kontrolleNullGrad(Ergebnis ergebnis, double abtriebVorlage, double widerstandVorlage) {
        for (Kette k : ketten) {
            String p = "konfig_" + k.nummer + "_";
            if (Math.abs(k.winkel) > 1e-9 || !"ok".equals(ergebnis.wert(p + "status"))) {
                continue;
            }
            double abtrieb = Double.parseDouble(ergebnis.wert(p + "abtrieb"));
            double widerstand = Double.parseDouble(ergebnis.wert(p + "widerstand"));
            double dA = 100.0 * (abtrieb - abtriebVorlage) / Math.abs(abtriebVorlage);
            double dW = 100.0 * (widerstand - widerstandVorlage) / Math.abs(widerstandVorlage);
            boolean gleich = Math.abs(dA) <= KONTROLLE_PROZENT && Math.abs(dW) <= KONTROLLE_PROZENT;
            ergebnis.setze("kontrolle_0grad_kette", k.zusatz.substring(1));
            ergebnis.setze("kontrolle_0grad_abtrieb_prozent", dA);
            ergebnis.setze("kontrolle_0grad_widerstand_prozent", dW);
            ergebnis.setze("kontrolle_0grad", gleich ? "ok" : "abweichung");
            melde(String.format(Locale.ROOT, "%sKontrolle 0 Grad: Vorlage Abtrieb %.4f / Widerstand %.5f, "
                    + "Kopie %s %.4f / %.5f - Unterschied %+.2f %% / %+.2f %%%s",
                    gleich ? "" : "WARNUNG ", abtriebVorlage, widerstandVorlage, k.zusatz.substring(1),
                    abtrieb, widerstand, dA, dW,
                    gleich ? "" : " (mehr als " + KONTROLLE_PROZENT + " %) - die Kopie rechnet nicht wie die Vorlage"));
            return;
        }
    }

    /** Die Zahlen einer Konfiguration, wie in Schritt 10 fuer die Master-Kette. */
    private void konfigurationAuslesen(Kette k, File ordner, Ergebnis ergebnis, String p,
                                       boolean notbremse) {
        File csvCl = new File(ordner, "verlauf_cl" + k.zusatz + ".csv");
        File csvCd = new File(ordner, "verlauf_cd" + k.zusatz + ".csv");
        verlaufExportieren(k.plot(REPORT_CL, PLOT_CL), k.report(REPORT_CL) + " Monitor", csvCl);
        verlaufExportieren(k.plot(REPORT_CD, PLOT_CD), k.report(REPORT_CD) + " Monitor", csvCd);
        double[] cl, cd;
        try {
            int fenster = notbremse ? MITTELN_UNRUHIG : MITTELN_RUHIG;
            cl = Statistik.letzteSchritte(Statistik.lesVerlauf(csvCl), fenster);
            cd = Statistik.letzteSchritte(Statistik.lesVerlauf(csvCd), fenster);
        } catch (IOException fehler) {
            throw new IllegalStateException("Verlauf nicht lesbar: " + fehler.getMessage());
        }
        if (cl.length == 0 || cd.length == 0) {
            throw new IllegalStateException("Verlauf von Cl oder Cd ist leer");
        }
        double clMittel = Statistik.mittel(cl);
        double cdMittel = Statistik.mittel(cd);
        double clStreuung = Statistik.relativeStreuung(cl);
        double cdStreuung = Statistik.relativeStreuung(cd);
        if (Math.abs(clMittel) < CL_BETRAG_MIN || Math.abs(clMittel) > CL_BETRAG_MAX) {
            throw new IllegalStateException(String.format(Locale.ROOT, "Cl = %.4g ist unplausibel",
                    clMittel));
        }
        boolean ruhig = clStreuung <= STREUUNG_GRENZE && cdStreuung <= STREUUNG_GRENZE;
        ergebnis.setze(p + "status", "ok");
        ergebnis.setze(p + "abtrieb", -clMittel);
        ergebnis.setze(p + "widerstand", cdMittel);
        ergebnis.setze(p + "cl", clMittel);
        ergebnis.setze(p + "cd", cdMittel);
        ergebnis.setze(p + "cl_streuung", clStreuung);
        ergebnis.setze(p + "cd_streuung", cdStreuung);
        ergebnis.setze(p + "stationaer", ruhig ? "ja" : "nein");
        ergebnis.setze(p + "konvergiert", (!notbremse && ruhig) ? "ja" : "nein");
        if (reportDa(k.report(REPORT_CPMIN))) {
            ergebnis.setze(p + "cp_min", reportWert(k.report(REPORT_CPMIN)));
        }
        for (String name : k.yplus()) {
            if (reportDa(name)) {
                ergebnis.setze(p + "yplus_max", reportWert(name));
                break;
            }
        }
        double rueck = rueckstroemungsAnteil(region(k.region()));
        if (!Double.isNaN(rueck)) {
            ergebnis.setze(p + "rueckstroemung", rueck);
        }
        wandwerteExportieren(region(k.region()), new File(ordner, WAND_DATEI + k.zusatz + ".csv"));
        melde(String.format(Locale.ROOT, "%s: Cl %.4f (Streuung %.2f %%), Cd %.4f%s", k.name(),
                clMittel, 100 * clStreuung, cdMittel, ruhig ? "" : " - UNRUHIG"));
    }

    /**
     * [V17.1] Die Namen passend zur Basis-Sim einstellen. Rueckgabe: true bei
     * der neuen Basis (Operation "Subtract_Master" ist da). Beide Zweige
     * setzen alle sechs Namen - so bleibt nichts von einem frueheren Lauf
     * in derselben Star-CCM+-Sitzung haengen.
     */
    private boolean namenWaehlen() {
        boolean neu = operation(sim.get(MeshOperationManager.class),
                "Subtract" + ENDUNG_MASTER) != null;
        OPERATION_SUBTRACT = neu ? "Subtract" + ENDUNG_MASTER : "Subtract";
        OPERATION_TRANSFORM = neu ? "Transform" + ENDUNG_MASTER : "Transform";
        REPORT_CL = neu ? "Cl" + ENDUNG_MASTER : "Cl";
        REPORT_CD = neu ? "Cd" + ENDUNG_MASTER : "Cd";
        REPORT_YPLUS = neu ? "YPlusMax" + ENDUNG_MASTER : "YPlus Max";
        REPORT_CPMIN = neu ? "CpMin" + ENDUNG_MASTER : "Cp Min";
        melde(neu
                ? "Basis-Sim mit den neuen Namen erkannt (" + OPERATION_SUBTRACT + ", "
                    + OPERATION_TRANSFORM + ", " + REPORT_CL + ", " + REPORT_CD + ", "
                    + REPORT_YPLUS + ", " + REPORT_CPMIN + ")"
                : "Basis-Sim mit den alten Namen (" + OPERATION_SUBTRACT + ", "
                    + OPERATION_TRANSFORM + ", " + REPORT_CL + ", " + REPORT_CD + ")");
        return neu;
    }

    private MeshOperation operation(MeshOperationManager ops, String name) {
        for (MeshOperation op : ops.getObjects()) {
            if (op.getPresentationName().equals(name)) {
                return op;
            }
        }
        return null;
    }

    private boolean regionDa(String name) {
        for (Region r : sim.getRegionManager().getRegions()) {
            if (r.getPresentationName().equals(name)) {
                return true;
            }
        }
        return false;
    }

    private boolean reportDa(String name) {
        try {
            return sim.getReportManager().getReport(name) != null;
        } catch (Exception keinerDa) {
            return false;
        }
    }

    // =======================================================================
    // Star-CCM+-Befehle, die je nach Version anders aussehen koennen
    // =======================================================================

    /**
     * [V1] STEP-Datei als neuen Part importieren.
     *
     * Diese Zeile unterscheidet sich zwischen den Versionen am staerksten -
     * die Zahl und Art der Argumente aendert sich fast jedes Jahr. Meldet
     * NetBeans hier einen Fehler: eine von Hand aufgezeichnete Zeile
     * "importCadPart(...)" nehmen und nur den Dateinamen durch
     * step.getAbsolutePath() ersetzen.
     */
    private void importiereStep(File step) {
        PartImportManager importeur = sim.get(PartImportManager.class);
        importeur.importCadPart(resolvePath(step.getAbsolutePath()),
                "SharpEdges", 30.0, 2, true, 1.0E-5, true, false);
    }

    /**
     * [V2] Alle Flaechen eines importierten Parts zu einer vereinen und sie
     * "Airfoil" nennen. Ein Name, eine Flaeche - egal wie viele Elemente.
     */
    private void flaechenVereinen(GeometryPart part) {
        Collection<PartSurface> flaechen = part.getPartSurfaces();
        if (flaechen.size() > 1 && part instanceof CadPart) {
            ((CadPart) part).combinePartSurfaces(flaechen);
        }
        for (PartSurface f : part.getPartSurfaces()) {
            f.setPresentationName(FLAECHE_PROFIL);
        }
    }

    /**
     * [V13] Eine STEP mit mehreren Koerpern (mehrere Elemente) legt Star-CCM+
     * als Sammel-Part (CompositePart) an, darin ein Part je Element
     * (Testlauf 12.11.2026, Slat-Fluegel). Die Elemente werden nach oben
     * geholt und der leere Sammel-Part geloescht - danach geht es weiter
     * wie bei mehreren einzelnen Parts ("Airfoil_Master", "Airfoil_Master 2" ...).
     */
    private List<GeometryPart> sammelPartsAufloesen(SimulationPartManager parts, List<GeometryPart> neu) {
        List<GeometryPart> ergebnis = new ArrayList<GeometryPart>();
        List<GeometryPart> sammel = new ArrayList<GeometryPart>();
        for (GeometryPart p : neu) {
            if (p instanceof CompositePart) {
                List<GeometryPart> elemente = new ArrayList<GeometryPart>(((CompositePart) p).getLeafParts());
                for (GeometryPart e : elemente) {
                    e.reparent(parts);
                }
                ergebnis.addAll(elemente);
                sammel.add(p);
            } else {
                ergebnis.add(p);
            }
        }
        if (!sammel.isEmpty()) {
            parts.removeParts(sammel);
            melde("Sammel-Part " + namen(sammel) + " aufgeloest: " + ergebnis.size() + " Element(e)");
        }
        return ergebnis;
    }

    /**
     * [V3] Die Eingaenge der Subtract-Operation neu setzen: der Luftblock,
     * was sonst schon drin war, und das neue Profil. Ziel bleibt der
     * Luftblock.
     */
    private void subtractEingaengeSetzen(SubtractPartsOperation subtract, GeometryPart farfield,
                                         List<GeometryPart> eingaenge) {
        subtract.getInputGeometryObjects().setQuery(null);
        subtract.getInputGeometryObjects().setObjects(eingaenge);
        subtract.setTargetPart((MeshPart) farfield);
    }

    /**
     * [V9] Die Verschiebung der Operation "Transform" setzen: y in Metern,
     * x und z bleiben, wie sie in der Basis-Sim stehen (x = wo das Profil im
     * Luftkasten sitzt). Rueckgabe: die gesetzte Verschiebung in Metern.
     */
    private double[] verschiebungSetzen(double yMeter) {
        MeshOperation op;
        try {
            op = sim.get(MeshOperationManager.class).getObject(OPERATION_TRANSFORM);
        } catch (Exception keineDa) {
            op = null;
        }
        if (!(op instanceof TransformPartsOperation)) {
            throw new IllegalStateException("Operation '" + OPERATION_TRANSFORM + "' fehlt in der "
                    + "Basis-Sim - ohne sie bliebe das Profil im Ursprung, also auf der Strasse");
        }
        TransformControl steuerung = ((TransformPartsOperation) op).getTransforms()
                .getObject(VERSCHIEBUNG);
        if (!(steuerung instanceof TranslationControl)) {
            throw new IllegalStateException("'" + VERSCHIEBUNG + "' in '" + OPERATION_TRANSFORM
                    + "' ist keine Verschiebung (Translate)");
        }
        Coordinate vektor = ((TranslationControl) steuerung).getTranslationVector();
        DoubleVector si = vektor.getSIValue();
        double[] neu = {si.getComponent(0), yMeter, si.getComponent(2)};
        Units meter = sim.getUnitsManager().getObject("m");
        vektor.setCoordinate(meter, meter, meter, new DoubleVector(neu));
        return neu;
    }

    /** [V4] Alte Loesung und Verlauf loeschen (sauberer Start je Kandidat). */
    private void loesungZuruecksetzen() {
        sim.getSolution().clearSolution();
    }

    /** [V5] Wie viele Schritte gerechnet wurden. */
    private int aktuelleIteration() {
        return sim.getSimulationIterator().getCurrentIteration();
    }

    /** [V20] "Maximum Steps" der Arbeitskopie setzen (die Basis-Sim auf der Platte bleibt, wie sie ist). */
    private void schrittGrenzeSetzen(int schritte) {
        SolverStoppingCriterion grenze = sim.getSolverStoppingCriterionManager()
                .getSolverStoppingCriterion(KRITERIUM_NOTBREMSE);
        if (!(grenze instanceof StepStoppingCriterion)) {
            throw new IllegalStateException("'" + KRITERIUM_NOTBREMSE + "' ist kein Schritt-Kriterium");
        }
        ((StepStoppingCriterion) grenze).setMaximumNumberSteps(schritte);
        melde("Maximum Steps = " + schritte);
    }

    /** [V20] Aktuelles "Maximum Steps" (nach einem Netzrezept evtl. anders als MAX_SCHRITTE). */
    private int schrittGrenze() {
        SolverStoppingCriterion grenze = sim.getSolverStoppingCriterionManager()
                .getSolverStoppingCriterion(KRITERIUM_NOTBREMSE);
        return grenze instanceof StepStoppingCriterion
                ? ((StepStoppingCriterion) grenze).getMaximumNumberSteps() : -1;
    }

    /** [V6] Hat dieses Abbruchkriterium ausgeloest? */
    private boolean kriteriumErfuellt(String name) {
        SolverStoppingCriterion kriterium =
                sim.getSolverStoppingCriterionManager().getSolverStoppingCriterion(name);
        return kriterium.getIsSatisfied();
    }

    /**
     * [V7] Bilder aller Szenen ablegen. Fehler werden nur gemeldet, nicht
     * weitergereicht - ohne Bilder ist der Kandidat trotzdem bewertet.
     */
    private void bilderAblegen(File ordner, boolean nurNetz) {
        double[] box;
        try {
            box = new double[] {profilExtrem(0, false), profilExtrem(0, true),
                                profilExtrem(1, false), profilExtrem(1, true)};
        } catch (Exception fehler) {
            box = null;
            melde("Profilgroesse fuer die Bildausschnitte nicht messbar ("
                    + fehler.getMessage() + ") - Bilder mit der Ansicht der Basis-Sim");
        }
        File netzOrdner = new File(new File(new File(ordner, BILDER_ORDNER), NETZ_ORDNER), "AoA_+0.0");
        for (Scene szene : sim.getSceneManager().getScenes()) {
            String roh = szene.getPresentationName();
            boolean istNetz = roh.contains("Netz") || roh.contains("Mesh");
            if (nurNetz && !istNetz) {
                continue;                     // [V22] steckt schon in den Winkelbildern
            }
            String name = roh.replaceAll("[^A-Za-z0-9_-]+", "_");
            File nah = nurNetz ? new File(netzOrdner, "nah.png") : new File(ordner, "bild_" + name + "_nah.png");
            File nachlauf = nurNetz ? new File(netzOrdner, "nachlauf.png")
                    : new File(ordner, "bild_" + name + "_nachlauf.png");
            if (nurNetz && !netzOrdner.isDirectory() && !netzOrdner.mkdirs()) {
                melde("Ordner nicht anlegbar: " + netzOrdner);
                continue;
            }
            if (box == null) {
                bild(szene, nurNetz ? nah : new File(ordner, "bild_" + name + ".png"), BILD_HOEHE_NAH);
                continue;
            }
            double laenge = box[1] - box[0];
            if (kameraSetzen(szene, box[0] - NAH_VORN * laenge, box[1] + NAH_HINTEN * laenge,
                    Math.min(0.0, box[2]) - 0.03 * laenge, box[3] + NAH_OBEN * laenge,
                    (double) BILD_BREITE / BILD_HOEHE_NAH)) {
                bild(szene, nah, BILD_HOEHE_NAH);
            }
            if (kameraSetzen(szene, box[0] - NACHLAUF_VORN * laenge, box[1] + NACHLAUF_HINTEN * laenge,
                    Math.min(0.0, box[2]) - 0.05 * laenge, box[3] + NACHLAUF_OBEN * laenge,
                    (double) BILD_BREITE / BILD_HOEHE_NACHLAUF)) {
                bild(szene, nachlauf, BILD_HOEHE_NACHLAUF);
            }
        }
    }

    /**
     * [V21] Bilder je Anstellwinkel in Phis Ordnerstruktur:
     *
     *     Bilder/<Groesse>/AoA_<Winkel>/nah.jpg  und  .../nachlauf.jpg
     *
     * <Groesse> ist der Name der Szene ohne "Master" (Velocity, CpT, Geometrie).
     * Die Szenen der Basis zeigen die Vorlage (Fluid_Master). Fuer jeden Winkel
     * stellt das Makro die Darstellungen jeder Szene kurz auf die Region der
     * Kette um (Region und gleichnamige Raender), macht die Bilder und stellt
     * danach alles zurueck. Netz-Szenen bleiben aussen vor (dafuer gibt es
     * netz_*.png). Ohne Sweep: ein Satz Bilder der Vorlage bei 0 Grad.
     * Bilder sind nicht wichtig fuers Ergebnis - Fehler werden nur gemeldet.
     */
    private int winkelBilderAblegen(File ordner) {
        Region vorlage;
        try {
            vorlage = region();
        } catch (Exception fehler) {
            melde("Bilder je Winkel nicht moeglich: " + fehler.getMessage());
            return 0;
        }
        List<Region> regionen = new ArrayList<Region>();
        List<Double> winkel = new ArrayList<Double>();
        if (ketten == null) {
            regionen.add(vorlage);
            winkel.add(0.0);
        } else {
            for (Kette k : ketten) {
                if (k.istMaster()) {
                    continue;
                }
                try {
                    regionen.add(region(k.region()));
                    winkel.add(k.winkel);
                } catch (Exception fehler) {
                    melde("Bilder " + k.name() + " nicht moeglich: " + fehler.getMessage());
                }
            }
        }
        int anzahl = 0;
        for (int i = 0; i < regionen.size(); i++) {
            Region ziel = regionen.get(i);
            String winkelOrdner = String.format(Locale.ROOT, "AoA_%+.1f", winkel.get(i));
            double[] box;
            try {
                box = new double[] {profilExtrem(ziel, 0, false), profilExtrem(ziel, 0, true),
                                    profilExtrem(ziel, 1, false), profilExtrem(ziel, 1, true)};
            } catch (Exception fehler) {
                melde("Bilder " + winkelOrdner + ": Profil nicht messbar (" + fehler.getMessage() + ")");
                continue;
            }
            double laenge = box[1] - box[0];
            for (Scene szene : sim.getSceneManager().getScenes()) {
                String name = szene.getPresentationName();
                if (name.contains("Netz") || name.contains("Mesh")) {
                    continue;
                }
                String groesse = name.replace("Master", "").replaceAll("[^A-Za-z0-9-]+", "_")
                        .replaceAll("^_+|_+$", "");
                if (groesse.isEmpty()) {
                    groesse = "Szene";
                }
                File zielOrdner = new File(new File(new File(ordner, BILDER_ORDNER), groesse), winkelOrdner);
                List<Runnable> zurueck = new ArrayList<Runnable>();
                try {
                    if (!ziel.equals(vorlage) && szeneUmstellen(szene, vorlage, ziel, zurueck) == 0) {
                        // Zeigt die Szene weder die Region noch einen Rand der Vorlage,
                        // saehe jeder Winkel gleich aus - dann lieber kein Bild.
                        melde("Hinweis: Szene '" + name + "' zeigt nichts aus " + vorlage.getPresentationName()
                                + " - keine Bilder je Winkel");
                        continue;
                    }
                    if (!zielOrdner.isDirectory() && !zielOrdner.mkdirs()) {
                        throw new IllegalStateException("Ordner nicht anlegbar: " + zielOrdner);
                    }
                    if (kameraSetzen(szene, box[0] - NAH_VORN * laenge, box[1] + NAH_HINTEN * laenge,
                            Math.min(0.0, box[2]) - 0.03 * laenge, box[3] + NAH_OBEN * laenge,
                            (double) WINKELBILD_BREITE / WINKELBILD_HOEHE_NAH)
                            && winkelBild(szene, zielOrdner, "nah", WINKELBILD_HOEHE_NAH)) {
                        anzahl++;
                    }
                    if (kameraSetzen(szene, box[0] - NACHLAUF_VORN * laenge, box[1] + NACHLAUF_HINTEN * laenge,
                            Math.min(0.0, box[2]) - 0.05 * laenge, box[3] + NACHLAUF_OBEN * laenge,
                            (double) WINKELBILD_BREITE / WINKELBILD_HOEHE_NACHLAUF)
                            && winkelBild(szene, zielOrdner, "nachlauf", WINKELBILD_HOEHE_NACHLAUF)) {
                        anzahl++;
                    }
                } catch (Exception fehler) {
                    melde("Bilder " + groesse + " " + winkelOrdner + " nicht moeglich: " + fehler.getMessage());
                } finally {
                    for (int r = zurueck.size() - 1; r >= 0; r--) {
                        try {
                            zurueck.get(r).run();
                        } catch (Exception fehler) {
                            melde("WARNUNG Szene '" + name + "' nicht zurueckgestellt: " + fehler.getMessage());
                        }
                    }
                }
            }
        }
        melde("Bilder je Winkel: " + anzahl + " in " + BILDER_ORDNER + "/");
        return anzahl;
    }

    /**
     * [V21] Alle Darstellungen einer Szene von der Vorlage auf die Region
     * einer Kette umstellen: die Region selbst und jeder Rand der Vorlage
     * werden durch die Region bzw. den gleichnamigen Rand der Kette ersetzt,
     * alles andere bleibt. Fuer jede geaenderte Darstellung kommt ein
     * Rueckweg in 'zurueck' (alte Auswahl oder alte Abfrage).
     */
    private int szeneUmstellen(Scene szene, Region vorlage, Region ziel, List<Runnable> zurueck) {
        int umgestellt = 0;
        for (Object d : szene.getDisplayerManager().getObjects()) {
            if (!(d instanceof Displayer)) {
                continue;
            }
            final PartGroup teile = ((Displayer) d).getInputParts();
            final List<NamedObject> alt = new ArrayList<NamedObject>(teile.getObjects());
            List<NamedObject> neu = new ArrayList<NamedObject>();
            boolean geaendert = false;
            for (NamedObject o : alt) {
                NamedObject ersatz = o;
                if (o.equals(vorlage)) {
                    ersatz = ziel;
                } else if (o instanceof Boundary && vorlage.equals(((Boundary) o).getRegion())) {
                    ersatz = gleichnamigerRand(ziel, o.getPresentationName());
                }
                if (ersatz != o) {
                    geaendert = true;
                }
                if (ersatz != null) {
                    neu.add(ersatz);
                }
            }
            if (!geaendert) {
                continue;
            }
            final boolean mitAbfrage = teile.hasQuery();
            final Query abfrage = mitAbfrage ? teile.getQuery() : null;
            zurueck.add(new Runnable() {
                public void run() {
                    // Erst die alte Auswahl, dann (falls es eine gab) die alte Abfrage -
                    // so stimmt es in beiden Faellen.
                    teile.setObjects(alt);
                    if (mitAbfrage) {
                        teile.setQuery(abfrage);
                    }
                }
            });
            teile.setQuery(null);
            teile.setObjects(neu);
            umgestellt++;
        }
        return umgestellt;
    }

    /** [V21] Der Rand der Region mit diesem Namen, sonst null (dann faellt er aus dem Bild). */
    private static Boundary gleichnamigerRand(Region region, String name) {
        for (Boundary b : region.getBoundaryManager().getBoundaries()) {
            if (b.getPresentationName().equals(name)) {
                return b;
            }
        }
        return null;
    }

    /** [V21] Ein Bild als JPEG, sonst PNG. Rueckgabe: ob eins entstanden ist. */
    private boolean winkelBild(Scene szene, File ordner, String name, int hoehe) {
        for (String endung : new String[] {".jpg", ".png"}) {
            File datei = new File(ordner, name + endung);
            try {
                szene.printAndWait(resolvePath(datei.getAbsolutePath()), 1, WINKELBILD_BREITE, hoehe, true, false);
                if (datei.isFile() && datei.length() > 0) {
                    return true;
                }
            } catch (Exception fehler) {
                melde("Bild '" + ordner.getName() + "/" + datei.getName() + "' nicht moeglich: "
                        + fehler.getMessage());
            }
        }
        return false;
    }

    /**
     * [V19] Nahaufnahmen des Netzes der Vorlage (Szenen mit "Netz" oder
     * "Mesh" im Namen) - dort, wo ein Mehrelement-Fluegel heikel ist:
     *   netz_gesamt.png        Fluegel mit Umgebung und Nachlauf (zeigt die feinen Zonen)
     *   netz_nase.png          Nase des Hauptelements
     *   netz_spalt_<k>.png     der Spalt vor Element k (Nase von Element k)
     *   netz_spalt_<k>_nah.png dasselbe, enger
     *   netz_hinterkante.png   Hinterkante des letzten Elements
     * Wo die Nasen liegen, steht in der Uebersicht (element_<k>_versatz_x_mm,
     * _y_mm, bezogen auf die Nase des Hauptelements). Bilder sind nicht
     * wichtig fuers Ergebnis: Ein Fehler hier wird nur gemeldet.
     */
    private void netzBilderAblegen(File ordner, Map<String, String> uebersicht) {
        try {
            Scene netz = null;
            for (Scene szene : sim.getSceneManager().getScenes()) {
                String name = szene.getPresentationName();
                if (netz == null && (name.contains("Netz") || name.contains("Mesh"))) {
                    netz = szene;
                }
            }
            if (netz == null || nasePosition == null) {
                melde("Hinweis: keine Netz-Szene gefunden - keine Nahaufnahmen des Netzes");
                return;
            }
            // [V22] Nahaufnahmen in Bilder/Netzdetails/ statt lose im Kandidatenordner
            File details = new File(new File(ordner, BILDER_ORDNER), NETZDETAIL_ORDNER);
            if (!details.isDirectory() && !details.mkdirs()) {
                throw new IllegalStateException("Ordner nicht anlegbar: " + details);
            }
            double verhaeltnis = (double) NETZBILD_BREITE / NETZBILD_HOEHE;
            double[] box = {profilExtrem(0, false), profilExtrem(0, true),
                            profilExtrem(1, false), profilExtrem(1, true)};
            double laenge = box[1] - box[0];
            if (kameraSetzen(netz, box[0] - 1.5 * laenge, box[1] + 4.5 * laenge,
                    -0.05 * laenge, box[3] + 1.8 * laenge, verhaeltnis)) {
                netzBild(netz, new File(details, "netz_gesamt.png"));
            }
            ausschnitt(netz, nasePosition[0], nasePosition[1], NETZBILD_NASE_M,
                    new File(details, "netz_nase.png"));
            int elemente = (int) Math.round(Uebergabe.zahl(uebersicht, "anzahl_elemente",
                    "anzahl_elemente fehlt in der Uebersicht"));
            for (int k = 2; k <= elemente; k++) {
                String x = uebersicht.get("element_" + k + "_versatz_x_mm");
                String y = uebersicht.get("element_" + k + "_versatz_y_mm");
                if (x == null || y == null) {
                    continue;
                }
                ausschnitt(netz, nasePosition[0] + Double.parseDouble(x.trim()) / 1000.0,
                        nasePosition[1] + Double.parseDouble(y.trim()) / 1000.0, NETZBILD_SPALT_M,
                        new File(details, "netz_spalt_" + k + ".png"));
                ausschnitt(netz, nasePosition[0] + Double.parseDouble(x.trim()) / 1000.0,
                        nasePosition[1] + Double.parseDouble(y.trim()) / 1000.0, NETZBILD_SPALT_NAH_M,
                        new File(details, "netz_spalt_" + k + "_nah.png"));
            }
            // Die Hinterkante des letzten Elements ist der hinterste Punkt des Fluegels;
            // beim Abtriebsfluegel liegt sie zugleich am hoechsten.
            ausschnitt(netz, box[1], box[3], NETZBILD_KANTE_M, new File(details, "netz_hinterkante.png"));
        } catch (Exception fehler) {
            melde("Hinweis: Nahaufnahmen des Netzes nicht moeglich (" + fehler.getMessage() + ")");
        }
    }

    /** Ein Bild der Szene um den Punkt (x | y), halbe Bildbreite in Metern. */
    private void ausschnitt(Scene szene, double x, double y, double halbeBreite, File datei) {
        double halbeHoehe = halbeBreite * NETZBILD_HOEHE / NETZBILD_BREITE;
        if (kameraSetzen(szene, x - halbeBreite, x + halbeBreite, y - halbeHoehe, y + halbeHoehe,
                (double) NETZBILD_BREITE / NETZBILD_HOEHE)) {
            netzBild(szene, datei);
        }
    }

    private void netzBild(Scene szene, File datei) {
        try {
            szene.printAndWait(resolvePath(datei.getAbsolutePath()), 1, NETZBILD_BREITE, NETZBILD_HOEHE,
                    true, false);
        } catch (Exception fehler) {
            melde("Bild '" + datei.getName() + "' nicht moeglich: " + fehler.getMessage());
        }
    }

    /**
     * [V19] Netz-Einstellungen aus netzrezept.txt in der Arbeitskopie
     * umstellen - an der Vernetzung der Vorlage (Mesh_Master bzw. die
     * Vernetzung, die "Subtract" vernetzt), BEVOR die Winkel-Ketten kopiert
     * werden; die Kopien erben alles. Die Basis-Sim selbst bleibt, wie sie ist.
     *
     * Zeilen der Datei (Schluessel = Wert, # leitet eine Bemerkung ein), sie
     * werden in der Reihenfolge der Datei abgearbeitet:
     *   regel_aus = VC_Nachlauf, ...           Netz-Regeln abschalten
     *   regel_an = ...                         wieder einschalten
     *   regel_name.<Regel> = <neuer Name>      Regel umbenennen
     *   regel_teile.<Regel> = Teil, Teil       Volumen-Regel: genau diese Teile
     *   regel_groesse_mm.<Regel> = 2.5         Zellgroesse der Regel (Volumen-Regel:
     *                                          Groesse im Volumen; Flaechen-Regel:
     *                                          Zielgroesse auf der Oberflaeche)
     *   regel_mindestgroesse_mm.<Regel> = 0.1  Flaechen-Regel: kleinste Groesse
     *   offset_abstand_mm = 15                 Abstand der Operation Offset_Master
     *                                          (die Huelle um den Fluegel)
     *   block_ecken_m.<Teil> = 4.9, 0, 5.7, 0.35  Quader-Teil (Zone_Fluegel, Zone_Nachlauf) neu
     *                                          zuschneiden: x vorn, y unten, x hinten, y oben in
     *                                          Metern (Nase des Fluegels bei x = 5,0; Strasse y = 0)
     * Surface Proximity einer Flaechen-Regel (feiner, wo Waende eng beieinander liegen):
     *   regel_naehe_punkte.<Regel> = 4         # Points in Gap (schaltet es ein)
     *   regel_naehe_richtung.<Regel> = beide   innen (duenne Hinterkante), aussen (Spalt), beide
     *   regel_naehe_untergrenze_mm.<Regel> = 0.2   Search Floor: kleiner wird dadurch nichts
     * Fuer Netzvergleiche (keine Netz-Einstellung, aber im selben Rezept praktisch):
     *   lauf_max_schritte = 4000               "Maximum Steps" der Rechnung
     *   lauf_kriterien = aus                   die Kriterien an Cl/Cd abschalten - die Rechnung
     *                                          laeuft dann genau bis Maximum Steps
     * Wandschichten (Prism Layer) einer Flaechen-Regel, z. B. Airfoil - nur
     * was in der Regel als eigene Einstellung eingeschaltet ist:
     *   regel_prism_schichten.<Regel> = 30               Anzahl der Schichten
     *   regel_prism_dicke_mm.<Regel> = 6                 Gesamtdicke
     *   regel_prism_streckung.<Regel> = 1.22             Wachstum von Schicht zu Schicht
     *   regel_prism_spaltfuellung_prozent.<Regel> = 25   Gap Fill Percentage: wie viel eines
     *                                                    Spalts die Schichten EINER Wand fuellen duerfen
     *   regel_prism_mindestdicke_prozent.<Regel> = 10    Minimum Thickness Percentage: darunter
     *                                                    laesst Star die Schichten ganz weg
     *   regel_prism_schichtabbau_prozent.<Regel> = 50    Layer Reduction Percentage: darunter
     *                                                    nimmt Star Schichten heraus (0 = nie)
     *   regel_prism_kernverhaeltnis.<Regel> = 0.5        Near Core Layer Aspect Ratio: aeusserste
     *                                                    Schicht passend zur Nachbarzelle (0 = aus)
     * Eine Zeile, die das Makro nicht kennt, ist ein Fehler - sonst bliebe ein
     * Tippfehler unbemerkt. Rueckgabe: Anzahl der angewendeten Zeilen.
     */
    private int netzRezeptAnwenden(Map<String, String> rezept) {
        MeshOperationManager ops = sim.get(MeshOperationManager.class);
        AutoMeshOperation netz = null;
        for (MeshOperation op : ops.getObjects()) {
            if (!(op instanceof AutoMeshOperation)) {
                continue;
            }
            for (Object eingang : op.getInputGeometryObjects().getObjects()) {
                if (eingang instanceof NamedObject
                        && ((NamedObject) eingang).getPresentationName().equals(PART_ERGEBNIS)) {
                    netz = (AutoMeshOperation) op;
                }
            }
        }
        if (netz == null) {
            throw new IllegalStateException("Netzrezept: keine Vernetzung gefunden, die '" + PART_ERGEBNIS
                    + "' vernetzt");
        }
        Units meter = sim.getUnitsManager().getObject("m");
        int zeilen = 0;
        for (Map.Entry<String, String> zeile : rezept.entrySet()) {
            String schluessel = zeile.getKey();
            String wert = zeile.getValue();
            int punkt = schluessel.indexOf('.');
            String art = punkt < 0 ? schluessel : schluessel.substring(0, punkt);
            String ziel = punkt < 0 ? "" : schluessel.substring(punkt + 1).trim();
            if (art.equals("regel_aus") || art.equals("regel_an")) {
                for (String name : wert.split(",")) {
                    netzRegel(netz, name.trim()).setEnableControl(art.equals("regel_an"));
                }
            } else if (art.equals("regel_name")) {
                netzRegel(netz, ziel).setPresentationName(wert);
            } else if (art.equals("regel_teile")) {
                CustomMeshControl regel = netzRegel(netz, ziel);
                if (!(regel instanceof VolumeCustomMeshControl)) {
                    throw new IllegalStateException("Netzrezept: regel_teile geht nur bei Volumen-Regeln, '"
                            + ziel + "' ist keine");
                }
                List<GeometryPart> teile = new ArrayList<GeometryPart>();
                for (String name : wert.split(",")) {
                    teile.add(sim.get(SimulationPartManager.class).getPart(name.trim()));
                }
                regel.getGeometryObjects().setQuery(null);
                regel.getGeometryObjects().setObjects(teile);
            } else if (art.equals("regel_groesse_mm") || art.equals("regel_mindestgroesse_mm")) {
                CustomMeshControl regel = netzRegel(netz, ziel);
                PartsRelativeOrAbsoluteSize groesse;
                if (art.equals("regel_mindestgroesse_mm")) {
                    groesse = regel.getCustomValues().get(PartsMinimumSurfaceSize.class);
                } else if (regel instanceof VolumeCustomMeshControl) {
                    groesse = regel.getCustomValues().get(VolumeControlSize.class);
                } else {
                    groesse = regel.getCustomValues().get(PartsTargetSurfaceSize.class);
                }
                if (groesse == null) {
                    throw new IllegalStateException("Netzrezept: in der Regel '" + ziel + "' ist diese "
                            + "Groesse nicht als eigene Einstellung eingeschaltet (" + art + ")");
                }
                groesse.getRelativeOrAbsoluteOption().setToAbsolute();
                groesse.setAbsoluteSize(zahlAus(schluessel, wert) / 1000.0, meter);
            } else if (art.equals("offset_abstand_mm")) {
                MeshOperation offset = operation(ops, neueBasis ? KETTE_OPERATIONEN[1] + ENDUNG_MASTER
                        : KETTE_OPERATIONEN[1]);
                if (!(offset instanceof OffsetPartsOperation)) {
                    throw new IllegalStateException("Netzrezept: Operation Offset nicht gefunden");
                }
                ((OffsetPartsOperation) offset).getDistance()
                        .setValueAndUnits(zahlAus(schluessel, wert) / 1000.0, meter);
            } else if (art.equals("lauf_max_schritte")) {
                // Fuer Netzvergleiche: laenger rechnen lassen als in der Basis eingestellt.
                SolverStoppingCriterion grenze = sim.getSolverStoppingCriterionManager()
                        .getSolverStoppingCriterion(KRITERIUM_NOTBREMSE);
                if (!(grenze instanceof StepStoppingCriterion)) {
                    throw new IllegalStateException("Netzrezept: '" + KRITERIUM_NOTBREMSE + "' ist kein "
                            + "Schritt-Kriterium");
                }
                ((StepStoppingCriterion) grenze).setMaximumNumberSteps((int) Math.round(zahlAus(schluessel, wert)));
            } else if (art.equals("lauf_kriterien")) {
                // "aus": nur noch Maximum Steps beendet die Rechnung - alle Netze laufen gleich lang.
                if (!wert.equals("aus") && !wert.equals("an")) {
                    throw new IllegalStateException("Netzrezept: lauf_kriterien = an oder aus, nicht '" + wert + "'");
                }
                for (SolverStoppingCriterion k : sim.getSolverStoppingCriterionManager().getObjects()) {
                    if (k instanceof MonitorIterationStoppingCriterion) {
                        k.setIsUsed(wert.equals("an"));
                    }
                }
            } else if (art.equals("regel_naehe_punkte") || art.equals("regel_naehe_richtung")
                    || art.equals("regel_naehe_untergrenze_mm")) {
                // "Surface Proximity" der Regel: feiner, wo zwei Waende eng beieinander liegen -
                // im Spalt (Richtung aussen) und in der duennen Hinterkante (Richtung innen).
                CustomMeshControl regel = netzRegel(netz, ziel);
                SurfaceProximity naehe = naeheDerRegel(regel);
                if (naehe == null) {
                    PartsSurfaceProximityOption schalter =
                            regel.getCustomConditions().get(PartsSurfaceProximityOption.class);
                    if (schalter == null) {
                        throw new IllegalStateException("Netzrezept: die Regel '" + ziel + "' hat keinen "
                                + "Schalter fuer Surface Proximity (nur Flaechen-Regeln)");
                    }
                    schalter.setSelected(PartsSurfaceProximityOption.Type.CUSTOM_VALUES);
                    naehe = naeheDerRegel(regel);
                }
                if (naehe == null) {
                    throw new IllegalStateException("Netzrezept: Surface Proximity der Regel '" + ziel
                            + "' laesst sich nicht einschalten");
                }
                if (art.equals("regel_naehe_punkte")) {
                    naehe.setNumPointsInGap(zahlAus(schluessel, wert));
                } else if (art.equals("regel_naehe_untergrenze_mm")) {
                    naehe.getFloor().setValueAndUnits(zahlAus(schluessel, wert) / 1000.0, meter);
                } else {
                    if (!(naehe instanceof PartsResurfacerSurfaceProximity)) {
                        throw new IllegalStateException("Netzrezept: bei der Regel '" + ziel + "' gibt es "
                                + "keine Suchrichtung (" + naehe.getClass().getSimpleName() + ")");
                    }
                    PartsResurfacerSurfaceProximity.SearchDirection richtung =
                            wert.equals("innen") ? PartsResurfacerSurfaceProximity.SearchDirection.INSIDE
                            : wert.equals("aussen") ? PartsResurfacerSurfaceProximity.SearchDirection.OUTSIDE
                            : wert.equals("beide") ? PartsResurfacerSurfaceProximity.SearchDirection.BOTH : null;
                    if (richtung == null) {
                        throw new IllegalStateException("Netzrezept: " + schluessel + " = innen, aussen "
                                + "oder beide, nicht '" + wert + "'");
                    }
                    ((PartsResurfacerSurfaceProximity) naehe).setSearchDirection(richtung);
                }
            } else if (art.equals("block_ecken_m")) {
                GeometryPart teil = sim.get(SimulationPartManager.class).getPart(ziel);
                if (!(teil instanceof SimpleBlockPart)) {
                    throw new IllegalStateException("Netzrezept: block_ecken_m geht nur bei Quader-Teilen, '"
                            + ziel + "' ist keiner");
                }
                String[] zahlen = wert.split(",");
                if (zahlen.length != 4) {
                    throw new IllegalStateException("Netzrezept: " + schluessel + " braucht vier Zahlen "
                            + "(x vorn, y unten, x hinten, y oben in Metern), nicht " + zahlen.length);
                }
                double[] e = new double[4];
                for (int i = 0; i < 4; i++) {
                    e[i] = zahlAus(schluessel, zahlen[i]);
                }
                if (e[2] <= e[0] || e[3] <= e[1]) {
                    throw new IllegalStateException("Netzrezept: " + schluessel + " - die zweite Ecke muss "
                            + "hinter und ueber der ersten liegen");
                }
                // Die Ausdehnung in z (Dicke der Scheibe) bleibt, wie sie in der Basis ist.
                SimpleBlockPart block = (SimpleBlockPart) teil;
                double z1 = block.getCorner1().getSIValue().getComponent(2);
                double z2 = block.getCorner2().getSIValue().getComponent(2);
                block.getCorner1().setCoordinate(meter, meter, meter, new DoubleVector(new double[] {e[0], e[1], z1}));
                block.getCorner2().setCoordinate(meter, meter, meter, new DoubleVector(new double[] {e[2], e[3], z2}));
            } else if (prismKlasse(art) != null) {
                String jetzt = prismSetzen(netzRegel(netz, ziel), art, prismKlasse(art),
                        zahlAus(schluessel, wert), meter);
                melde("Netzrezept: " + schluessel + " = " + wert + "  (steht jetzt auf " + jetzt + ")");
                zeilen++;
                continue;
            } else {
                StringBuilder prism = new StringBuilder();
                for (String[] paar : PRISM_EINSTELLUNGEN) {
                    prism.append(", ").append(paar[0]).append(".<Regel>");
                }
                throw new IllegalStateException("Netzrezept: Zeile '" + schluessel + "' kennt das Makro "
                        + "nicht (erlaubt: regel_aus, regel_an, regel_name.<Regel>, regel_teile.<Regel>, "
                        + "regel_groesse_mm.<Regel>, regel_mindestgroesse_mm.<Regel>, offset_abstand_mm, "
                        + "block_ecken_m.<Teil>, lauf_max_schritte, lauf_kriterien, regel_naehe_punkte.<Regel>, "
                        + "regel_naehe_richtung.<Regel>, regel_naehe_untergrenze_mm.<Regel>" + prism + ")");
            }
            melde("Netzrezept: " + schluessel + " = " + wert);
            zeilen++;
        }
        return zeilen;
    }

    private CustomMeshControl netzRegel(AutoMeshOperation netz, String name) {
        List<String> vorhanden = new ArrayList<String>();
        for (CustomMeshControl regel : netz.getCustomMeshControls().getObjects()) {
            if (regel.getPresentationName().equals(name)) {
                return regel;
            }
            vorhanden.add(regel.getPresentationName());
        }
        throw new IllegalStateException("Netzrezept: Netz-Regel '" + name + "' gibt es nicht - vorhanden: "
                + vorhanden);
    }

    /** Der Wert "Surface Proximity" einer Regel - nur da, wenn der Schalter auf Custom steht. */
    private static SurfaceProximity naeheDerRegel(CustomMeshControl regel) {
        for (Object kind : ((ClientServerObjectManager<?>) regel.getCustomValues()).getObjects()) {
            if (kind instanceof SurfaceProximity) {
                return (SurfaceProximity) kind;
            }
        }
        return null;
    }

    private static String prismKlasse(String art) {
        for (String[] paar : PRISM_EINSTELLUNGEN) {
            if (paar[0].equals(art)) {
                return paar[1];
            }
        }
        return null;
    }

    /** Ein Kind eines Einstellungs-Ordners ueber den Namen seiner Klasse finden (ohne die Klasse zu importieren). */
    private static ClientServerObject kindNachKlasse(Object ordner, String klasse) {
        if (!(ordner instanceof ClientServerObjectManager)) {
            return null;
        }
        for (Object kind : ((ClientServerObjectManager<?>) ordner).getObjects()) {
            if (kind instanceof ClientServerObject && kind.getClass().getSimpleName().equals(klasse)) {
                return (ClientServerObject) kind;
            }
        }
        return null;
    }

    /** Die Wandschicht-Einstellungen, die in einer Regel als eigene Einstellung da sind. */
    private static List<ClientServerObject> prismDinge(CustomMeshControl regel) {
        List<ClientServerObject> dinge = new ArrayList<ClientServerObject>();
        Object prism = kindNachKlasse(regel.getCustomValues(), PRISM_WERTE);
        if (prism instanceof ClientServerObjectManager) {
            for (Object kind : ((ClientServerObjectManager<?>) prism).getObjects()) {
                if (kind instanceof ClientServerObject) {
                    dinge.add((ClientServerObject) kind);
                }
            }
        }
        return dinge;
    }

    /**
     * [V19] Eine Wandschicht-Einstellung einer Netz-Regel setzen. Rueckgabe:
     * der Wert, wie er danach in Star-CCM+ steht (zurueckgelesen).
     */
    private String prismSetzen(CustomMeshControl regel, String art, String klasse, double wert, Units meter) {
        ClientServerObject ding = null;
        List<String> vorhanden = new ArrayList<String>();
        for (ClientServerObject kind : prismDinge(regel)) {
            vorhanden.add(kind.getClass().getSimpleName());
            if (kind.getClass().getSimpleName().equals(klasse)) {
                ding = kind;
            }
        }
        if (ding == null) {
            throw new IllegalStateException("Netzrezept: in der Regel '" + regel.getPresentationName()
                    + "' ist die Wandschicht-Einstellung " + klasse + " nicht als eigene Einstellung "
                    + "eingeschaltet (" + art + ") - vorhanden: " + vorhanden);
        }
        if (ding instanceof PartsRelativeOrAbsoluteSize) {
            ((PartsRelativeOrAbsoluteSize) ding).getRelativeOrAbsoluteOption().setToAbsolute();
            ((PartsRelativeOrAbsoluteSize) ding).setAbsoluteSize(wert / 1000.0, meter);
        } else if (ding instanceof RelativeOrAbsoluteSize) {
            ((RelativeOrAbsoluteSize) ding).getRelativeOrAbsoluteOption().setToAbsolute();
            ((RelativeOrAbsoluteSize) ding).setAbsoluteSize(wert / 1000.0, meter);
        } else {
            zahlSetzen(ding, wert, klasse);
        }
        return zahlLesen(ding);
    }

    /**
     * Eine Zahl in ein Einstellungs-Objekt schreiben: direkt, wenn es selbst
     * eine Zahl mit Einheit oder eine ganze Zahl ist - sonst ueber die EINE
     * Abfrage des Objekts, die so etwas liefert (bei PrismLayerStretching die
     * Streckung, bei NumPrismLayers die Anzahl). Wie die Abfrage heisst, muss
     * das Makro dafuer nicht wissen.
     */
    private static void zahlSetzen(Object ding, double wert, String wofuer) {
        if (ding instanceof ScalarPhysicalQuantity) {
            ((ScalarPhysicalQuantity) ding).setValue(wert);
        } else if (ding instanceof IntegerValue) {
            ((IntegerValue) ding).getQuantity().setValue((double) Math.round(wert));
        } else {
            zahlSetzen(zahlTraeger(ding, wofuer), wert, wofuer);
        }
    }

    /** Das Zahl-Objekt in einem Einstellungs-Objekt (siehe zahlSetzen). */
    private static Object zahlTraeger(Object ding, String wofuer) {
        List<Method> wege = new ArrayList<Method>();
        List<String> alle = new ArrayList<String>();
        for (Method weg : ding.getClass().getMethods()) {
            if (weg.getParameterTypes().length != 0 || weg.getDeclaringClass() == Object.class) {
                continue;
            }
            alle.add(weg.getName() + "():" + weg.getReturnType().getSimpleName());
            if (ScalarPhysicalQuantity.class.isAssignableFrom(weg.getReturnType())
                    || IntegerValue.class.isAssignableFrom(weg.getReturnType())) {
                wege.add(weg);
            }
        }
        if (wege.size() != 1) {
            throw new IllegalStateException("Netzrezept: bei " + wofuer + " ist nicht eindeutig, wo die Zahl "
                    + "steht (" + wege.size() + " Moeglichkeiten) - Abfragen von "
                    + ding.getClass().getName() + ": " + alle);
        }
        try {
            return wege.get(0).invoke(ding);
        } catch (Exception fehler) {
            throw new IllegalStateException("Netzrezept: " + wofuer + "." + wege.get(0).getName()
                    + "() geht nicht: " + fehler);
        }
    }

    /** Den Wert eines Einstellungs-Objekts als Text - fuers Protokoll. Wirft nicht. */
    private static String zahlLesen(Object ding) {
        try {
            if (ding instanceof PartsRelativeOrAbsoluteSize) {
                return String.format(Locale.ROOT, "%.4g mm",
                        1000.0 * ((PartsRelativeOrAbsoluteSize) ding).getAbsoluteSizeValue().getSIValue());
            }
            if (ding instanceof RelativeOrAbsoluteSize) {
                return zahlLesen(((RelativeOrAbsoluteSize) ding).getAbsoluteSizeValue());
            }
            if (ding instanceof ScalarPhysicalQuantity) {
                return String.format(Locale.ROOT, "%.4g", ((ScalarPhysicalQuantity) ding).getValue());
            }
            if (ding instanceof IntegerValue) {
                return String.valueOf(((IntegerValue) ding).getValue());
            }
            return zahlLesen(zahlTraeger(ding, ding.getClass().getSimpleName()));
        } catch (RuntimeException unlesbar) {
            return "?";
        }
    }

    /** Eine Netz-Regel in einer Zeile: an/aus, Groessen, Wandschichten - fuers Protokoll. Wirft nicht. */
    private static String regelBeschreiben(CustomMeshControl regel) {
        StringBuilder s = new StringBuilder();
        try {
            if (!regel.getEnableControl()) {
                s.append(" [AUS]");
            }
            for (Object kind : ((ClientServerObjectManager<?>) regel.getCustomValues()).getObjects()) {
                if (kind instanceof PartsRelativeOrAbsoluteSize) {
                    s.append(" | ").append(kind.getClass().getSimpleName()).append(" ").append(zahlLesen(kind));
                }
            }
            SurfaceProximity naehe = naeheDerRegel(regel);
            if (naehe != null) {
                s.append(String.format(Locale.ROOT, " | Surface Proximity: %.4g Punkte, Untergrenze %.4g mm",
                        naehe.getNumPointsInGap(), 1000.0 * naehe.getFloor().getSIValue()));
                if (naehe instanceof PartsResurfacerSurfaceProximity) {
                    s.append(", Richtung ").append(((PartsResurfacerSurfaceProximity) naehe).getSearchDirection());
                }
            }
            List<ClientServerObject> prism = prismDinge(regel);
            if (!prism.isEmpty()) {
                s.append(" | Wandschichten:");
                for (ClientServerObject ding : prism) {
                    s.append(" ").append(ding.getClass().getSimpleName()).append("=").append(zahlLesen(ding));
                }
            }
        } catch (RuntimeException unlesbar) {
            s.append(" | (Einstellungen nicht lesbar: ").append(unlesbar.getMessage()).append(")");
        }
        return s.toString();
    }

    private static double zahlAus(String schluessel, String wert) {
        try {
            return Double.parseDouble(wert.trim().replace(',', '.'));
        } catch (NumberFormatException keineZahl) {
            throw new IllegalStateException("Netzrezept: '" + schluessel + " = " + wert + "' ist keine Zahl");
        }
    }

    /** Ein Bild ablegen; Fehler nur melden. */
    private void bild(Scene szene, File datei, int hoehe) {
        try {
            szene.printAndWait(resolvePath(datei.getAbsolutePath()), 1, BILD_BREITE, hoehe, true, false);
        } catch (Exception fehler) {
            melde("Bild '" + datei.getName() + "' nicht moeglich: " + fehler.getMessage());
        }
    }

    /**
     * [V12] Kamera der Szene auf das Rechteck x0..x1, y0..y1 (Meter) setzen:
     * Blick von vorn auf die 2D-Ebene (z = 0), Parallelprojektion, so dass
     * das Rechteck ins Bildformat passt. Rueckgabe false = nicht moeglich.
     */
    private boolean kameraSetzen(Scene szene, double x0, double x1, double y0, double y1,
                                 double seitenverhaeltnis) {
        try {
            double mx = 0.5 * (x0 + x1);
            double my = 0.5 * (y0 + y1);
            double halbeHoehe = Math.max(0.5 * (y1 - y0), 0.5 * (x1 - x0) / seitenverhaeltnis);
            CurrentView ansicht = szene.getCurrentView();
            ansicht.setFocalPoint(new DoubleVector(new double[] {mx, my, 0.0}));
            ansicht.setPosition(new DoubleVector(new double[] {mx, my, 10.0}));
            ansicht.setViewUp(new DoubleVector(new double[] {0.0, 1.0, 0.0}));
            ansicht.setProjectionModeToParallel();
            ansicht.setParallelScale(halbeHoehe);
            return true;
        } catch (Exception fehler) {
            melde("Ansicht fuer '" + szene.getPresentationName() + "' nicht setzbar: "
                    + fehler.getMessage());
            return false;
        }
    }

    /**
     * [V8] Das Profil dem Rand "Airfoil" und der Netz-Regel "Airfoil"
     * zuordnen. Profilflaechen sind die Ergebnisflaechen von "Subtract",
     * deren Name mit "Airfoil_Master" beginnt ("Airfoil_Master.Airfoil",
     * "Airfoil_Master 2.Airfoil", ...). Ohne diesen Schritt hinge das Profil
     * an keinem Wand-Rand (Cl = 0) und haette kein feines Netz.
     * Rueckgabe: true, wenn sich etwas geaendert hat.
     */
    private boolean profilZuordnen() {
        GeometryPart ergebnisPart = sim.get(SimulationPartManager.class).getPart(PART_ERGEBNIS);
        List<PartSurface> profil = new ArrayList<PartSurface>();
        for (PartSurface f : ergebnisPart.getPartSurfaces()) {
            if (f.getPresentationName().startsWith(PART_PROFIL)) {
                profil.add(f);
            }
        }
        if (profil.isEmpty()) {
            throw new IllegalStateException("Subtract liefert keine Flaechen von '" + PART_PROFIL
                    + "' - haengt das Profil an der Operation?");
        }
        boolean geaendert = false;
        Boundary rand = region().getBoundaryManager().getBoundary(RAND_AIRFOIL);
        if (!gleich(rand.getPartSurfaceGroup().getObjects(), profil)) {
            rand.getPartSurfaceGroup().setObjects(profil);
            geaendert = true;
        }
        List<CustomMeshControl> regeln = profilRegeln();
        for (CustomMeshControl regel : regeln) {
            if (!gleich(regel.getGeometryObjects().getObjects(), profil)) {
                regel.getGeometryObjects().setQuery(null);
                regel.getGeometryObjects().setObjects(profil);
                geaendert = true;
            }
        }
        melde("Profil " + namen(profil) + " -> Rand " + RAND_AIRFOIL + " und "
                + regeln.size() + " Netz-Regel(n) '" + REGEL_PROFIL + "'");
        return geaendert;
    }

    /**
     * [V10] Der tiefste Punkt des Profils in Metern ueber der Strasse (y = 0):
     * kleinster Flaechenmittelpunkt ("Centroid", y-Anteil) auf dem Rand
     * "Airfoil". Dafuer wird kurz ein Minimum-Report angelegt und gleich
     * wieder entfernt.
     */
    private double tiefsterPunktProfil() {
        return profilExtrem(region(), 1, false);
    }

    /**
     * [V10] Kleinster oder groesster Wert einer Koordinate (0 = x, 1 = y) der
     * Flaechenmittelpunkte am Rand "Airfoil", in Metern. Dafuer wird kurz
     * ein Minimum- bzw. Maximum-Report angelegt und gleich wieder entfernt.
     */
    /**
     * [V15] Abloesung erkennen (13.11.2026): Welcher Anteil der Profiloberflaeche
     * hat Rueckstroemung? Gemessen an der Wandschubspannung in x-Richtung - die
     * Luft laeuft am Fluegel von vorn nach hinten, wo die Schubspannung nach
     * vorn zeigt, stroemt sie zurueck, die Grenzschicht ist dort abgeloest.
     * Flaechengewichtet ueber den Rand "Airfoil", also 0 ... 1.
     *
     * Etwas Rueckstroemung gibt es auch ohne Abloesung: an jeder Nase vom
     * Staupunkt bis zur Vorderkante (einige Prozent). Abgeloeste Flaps liegen
     * deutlich darueber - die Grenze steht in der Laufkonfiguration als
     * Nebenbedingung (z. B. "rueckstroemung < 0.10"), nicht hier.
     *
     * Gemessen wird der letzte Schritt. Scheitert die Messung, ist der
     * Kandidat nicht verloren - dann fehlt nur dieser Wert (NaN).
     */
    private double rueckstroemungsAnteil() {
        return rueckstroemungsAnteil(region());
    }

    private double rueckstroemungsAnteil(Region region) {
        FieldFunctionManager felder = sim.getFieldFunctionManager();
        ReportManager reports = sim.getReportManager();
        UserFieldFunction feld = null;
        AreaAverageReport mittel = null;
        try {
            Boundary rand = region.getBoundaryManager().getBoundary(RAND_AIRFOIL);
            feld = felder.createFieldFunction();
            feld.setPresentationName("FSE Rueckstroemung");
            feld.setFunctionName("FseRueckstroemung");
            feld.setDefinition("($$WallShearStress[0] < 0) ? 1 : 0");
            mittel = reports.createReport(AreaAverageReport.class);
            mittel.setPresentationName("FSE Rueckstroemung");
            mittel.setFieldFunction(feld);
            mittel.getParts().setObjects(rand);
            double anteil = mittel.getReportMonitorValue();
            if (Double.isNaN(anteil) || anteil < -1e-9 || anteil > 1 + 1e-9) {
                throw new IllegalStateException("Anteil " + anteil + " liegt nicht zwischen 0 und 1");
            }
            return Math.max(0.0, Math.min(1.0, anteil));
        } catch (Exception fehler) {
            melde("Rueckstroemung nicht messbar (" + fehler.getMessage() + ") - Wert fehlt");
            return Double.NaN;
        } finally {
            try {
                if (mittel != null) reports.removeObjects(mittel);
                if (feld != null) felder.removeObjects(feld);
            } catch (Exception egal) {
                // Aufraeumen ist nicht wichtig genug, um den Kandidaten zu kosten.
            }
        }
    }

    /**
     * [V24] Werte an der Profiloberflaeche als Tabelle ablegen: je
     * Flaechenelement des Randes Airfoil die Lage (Centroid x, y in m), Wall
     * y+, Wandschubspannung (x, y in Pa) und Cp. Damit sieht das Werkzeug,
     * WO das hoechste y+ liegt und WO die Stroemung abloest (Schubspannung
     * entgegen der Stroemung). Nur Zusatz: Ein Fehler wird gemeldet, der
     * Kandidat rechnet weiter.
     */
    private void wandwerteExportieren(Region region, File datei) {
        TableManager tabellen = sim.getTableManager();
        XyzInternalTable tabelle = null;
        try {
            Boundary rand = region.getBoundaryManager().getBoundary(RAND_AIRFOIL);
            FieldFunctionManager felder = sim.getFieldFunctionManager();
            FieldFunction lage = felder.getFunction("Centroid");
            FieldFunction schub = felder.getFunction("WallShearStress");
            tabelle = tabellen.createTable(XyzInternalTable.class);
            tabelle.setPresentationName("FSE Wandwerte");
            tabelle.setFieldFunctions(Arrays.asList(lage.getComponentFunction(0),
                    lage.getComponentFunction(1), felder.getFunction("WallYplus"),
                    schub.getComponentFunction(0), schub.getComponentFunction(1),
                    felder.getFunction(FELDFUNKTION_CP)));
            tabelle.getParts().setObjects(rand);
            tabelle.extract();
            tabelle.export(resolvePath(datei.getAbsolutePath()), ",");
            melde("Wandwerte abgelegt: " + datei.getName());
        } catch (Exception fehler) {
            melde("Hinweis: Wandwerte nicht ablegbar (" + fehler.getMessage() + ")");
        } finally {
            try {
                if (tabelle != null) tabellen.removeObjects(tabelle);
            } catch (Exception egal) {
                // Aufraeumen ist nicht wichtig genug, um den Kandidaten zu kosten.
            }
        }
    }

    private double profilExtrem(int achse, boolean groesster) {
        return profilExtrem(region(), achse, groesster);
    }

    private double profilExtrem(Region region, int achse, boolean groesster) {
        Boundary rand = region.getBoundaryManager().getBoundary(RAND_AIRFOIL);
        ReportManager reports = sim.getReportManager();
        MinMaxReportBase messung = groesster ? reports.createReport(MaxReport.class)
                : reports.createReport(MinReport.class);
        try {
            messung.setPresentationName("FSE Profilmass");
            messung.setFieldFunction(sim.getFieldFunctionManager().getFunction("Centroid")
                    .getComponentFunction(achse));
            messung.getParts().setObjects(rand);
            messung.setUnits(sim.getUnitsManager().getObject("m"));
            return messung.getReportMonitorValue();
        } finally {
            reports.removeObjects(messung);
        }
    }

    /**
     * [V11] Die Basis-Simulation pruefen, bevor Zeit ins Vernetzen geht:
     *
     *  - Cl und Cd messen in Richtung (0, 1, 0) bzw. (1, 0, 0) - das Makro
     *    rechnet Abtrieb = -Cl. Messen sie mehr als den Rand "Airfoil" der
     *    Region (Cd in der Basis vom 11.11. auch Ground, Inlet, Outlet,
     *    Top), werden ihre Parts auf diesen Rand gesetzt.
     *  - Cl und Cd rechnen mit derselben Referenzgeschwindigkeit, -dichte
     *    und -flaeche. Die Feldfunktion "Pressure Coefficient" (nur Bilder
     *    und Cp Min) bekommt die Werte von Cl gesetzt, wenn sie abweicht -
     *    sie ist in Star-CCM+ 2606 im Baum schwer zu finden (12.11.2026).
     *  - Die Referenzgeschwindigkeit ist die, mit der die Luft am Inlet
     *    einstroemt (wenn dort ein fester Wert steht).
     *
     * Warum: Genau das war in den Basis-Sims schon falsch (Cd zaehlte die
     * Raender des Luftkastens mit; Cl/Cd/Cp rechneten mit 15 m/s, die Luft
     * stroemte mit 16 m/s). In den Zahlen faellt so etwas nicht auf, weil
     * alle Kandidaten gleich falsch sind - deshalb hier der harte Abbruch.
     */
    private void basisPruefen(Ergebnis ergebnis) {
        ForceCoefficientReport cl = kraftReport(REPORT_CL, new double[] {0, 1, 0});
        ForceCoefficientReport cd = kraftReport(REPORT_CD, new double[] {1, 0, 0});
        double v = cl.getReferenceVelocity().getSIValue();
        double rho = cl.getReferenceDensity().getSIValue();
        double flaeche = cl.getReferenceArea().getSIValue();
        bezugGleich("Referenzgeschwindigkeit", "Report " + REPORT_CD,
                cd.getReferenceVelocity().getSIValue(), v, "m/s");
        bezugGleich("Referenzdichte", "Report " + REPORT_CD,
                cd.getReferenceDensity().getSIValue(), rho, "kg/m^3");
        bezugGleich("Referenzflaeche", "Report " + REPORT_CD,
                cd.getReferenceArea().getSIValue(), flaeche, "m^2");

        FieldFunction f = sim.getFieldFunctionManager().getFunction(FELDFUNKTION_CP);
        if (!(f instanceof PressureCoefficientFunction)) {
            throw new IllegalStateException("Feldfunktion " + FELDFUNKTION_CP
                    + " ist kein Pressure Coefficient");
        }
        PressureCoefficientFunction cp = (PressureCoefficientFunction) f;
        cpAngleichen(cp, v, rho);

        Double inlet = inletGeschwindigkeit();
        if (inlet == null) {
            melde("Hinweis: am Rand " + RAND_INLET + " steht keine feste Geschwindigkeit - "
                    + "nicht gegen die Referenz in Cl geprueft");
        } else if (Math.abs(inlet - v) > BEZUG_TOLERANZ * Math.abs(v)) {
            throw new IllegalStateException(String.format(Locale.ROOT,
                    "am Rand %s stroemt die Luft mit %.3f m/s ein, Cl, Cd und Cp beziehen sich "
                    + "aber auf %.3f m/s - die Beiwerte waeren um %.1f %% falsch. Referenz"
                    + "geschwindigkeit in Cl, Cd und Pressure Coefficient angleichen",
                    RAND_INLET, inlet, v, 100 * ((inlet * inlet) / (v * v) - 1)));
        }
        ergebnis.setze("v_ref_m_s", v);
        ergebnis.setze("rho_ref_kg_m3", rho);
        ergebnis.setze("a_ref_m2", flaeche);
        melde(String.format(Locale.ROOT, "Basis geprueft: Cl, Cd, Cp mit %.3f m/s, %.4f kg/m^3, "
                + "A = %.4f m^2, nur am Rand %s", v, rho, flaeche, RAND_AIRFOIL));
    }

    /**
     * [V11] Pressure Coefficient auf die Bezugswerte von Cl setzen, wenn sie
     * abweichen. Cp geht in keine Bewertung ein (nur Bilder und Cp Min),
     * deshalb hier angleichen statt abbrechen - im Protokoll steht, was
     * vorher drinstand. Die Basis-Sim selbst wird nicht gespeichert.
     */
    private void cpAngleichen(PressureCoefficientFunction cp, double v, double rho) {
        double cpV = cp.getReferenceVelocity().getSIValue();
        double cpRho = cp.getReferenceDensity().getSIValue();
        boolean vAnders = Math.abs(cpV - v) > BEZUG_TOLERANZ * Math.abs(v);
        boolean rhoAnders = Math.abs(cpRho - rho) > BEZUG_TOLERANZ * Math.abs(rho);
        if (vAnders) {
            cp.getReferenceVelocity().setValueAndUnits(v, sim.getUnitsManager().getObject("m/s"));
        }
        if (rhoAnders) {
            cp.getReferenceDensity().setValueAndUnits(rho, sim.getUnitsManager().getObject("kg/m^3"));
        }
        if (vAnders || rhoAnders) {
            melde(String.format(Locale.ROOT, "Pressure Coefficient angeglichen: %.3f m/s, %.4f kg/m^3 "
                    + "(stand auf %.3f m/s, %.4f kg/m^3)", v, rho, cpV, cpRho));
        }
    }

    /** [V11] Kraftbeiwert-Report holen und Richtung und Teile pruefen. */
    private ForceCoefficientReport kraftReport(String name, double[] richtung) {
        return kraftReport(name, richtung, region());
    }

    private ForceCoefficientReport kraftReport(String name, double[] richtung, Region bereich) {
        Report r = sim.getReportManager().getReport(name);
        if (!(r instanceof ForceCoefficientReport)) {
            throw new IllegalStateException("Report '" + name + "' ist kein Force Coefficient");
        }
        ForceCoefficientReport k = (ForceCoefficientReport) r;
        DoubleVector d = k.getDirection().getInternalVector();
        double betrag = Math.sqrt(d.get(0) * d.get(0) + d.get(1) * d.get(1) + d.get(2) * d.get(2));
        for (int i = 0; i < 3; i++) {
            if (betrag == 0 || Math.abs(d.get(i) / betrag - richtung[i]) > 1e-6) {
                throw new IllegalStateException(String.format(Locale.ROOT,
                        "Report '%s' misst in Richtung (%g, %g, %g), erwartet (%g, %g, %g) - "
                        + "das Makro rechnet Abtrieb = -%s", name, d.get(0), d.get(1), d.get(2),
                        richtung[0], richtung[1], richtung[2], REPORT_CL));
            }
        }
        String region = bereich.getPresentationName();
        List<String> fremd = new ArrayList<String>();
        int profil = 0;
        for (NamedObject o : k.getParts().getObjects()) {
            String n = o.getPresentationName();
            boolean istProfil = o instanceof Boundary
                    && (n.equals(RAND_AIRFOIL) || n.endsWith(": " + RAND_AIRFOIL))
                    && ((Boundary) o).getRegion().getPresentationName().equals(region);
            if (istProfil) {
                profil++;
            } else {
                fremd.add(n);
            }
        }
        if (!fremd.isEmpty() || profil == 0) {
            // Eindeutig, was gemeint ist: nur der Profilrand dieser Region.
            // Also setzen statt abbrechen - die Stelle ist in der Oberflaeche
            // schwer zu finden (12.11.2026). Im Protokoll steht, was vorher
            // drin war; die Basis-Sim selbst wird nicht gespeichert.
            Boundary rand = bereich.getBoundaryManager().getBoundary(RAND_AIRFOIL);
            List<NamedObject> nur = new ArrayList<NamedObject>();
            nur.add(rand);
            k.getParts().setQuery(null);
            k.getParts().setObjects(nur);
            melde("Report " + name + " korrigiert: misst jetzt nur den Rand " + RAND_AIRFOIL
                    + " der Region " + region + " (vorher " + (profil == 0 ? "ohne ihn" : "auch")
                    + (fremd.isEmpty() ? "" : " " + fremd) + ")");
        }
        return k;
    }

    /**
     * [V11] Die feste Einstroemgeschwindigkeit am Inlet in m/s - oder null,
     * wenn dort keine feste Zahl steht (Tabelle, Feldfunktion) oder sie sich
     * nicht lesen laesst. Dann wird nur gemeldet, nicht abgebrochen.
     */
    private Double inletGeschwindigkeit() {
        try {
            Boundary inlet = region().getBoundaryManager().getBoundary(RAND_INLET);
            ProfileMethod methode = inlet.getValues().get(VelocityMagnitudeProfile.class).getMethod();
            if (!(methode instanceof ConstantScalarProfileMethod)) {
                return null;
            }
            return ((ConstantScalarProfileMethod) methode).getQuantity().getSIValue();
        } catch (Exception nichtLesbar) {
            return null;
        }
    }

    private void bezugGleich(String was, String wo, double ist, double soll, String einheit) {
        if (Math.abs(ist - soll) > BEZUG_TOLERANZ * Math.abs(soll)) {
            throw new IllegalStateException(String.format(Locale.ROOT,
                    "%s in %s ist %.5g %s, in Report %s %.5g %s - in der Basis-Sim angleichen "
                    + "(sonst sind die Beiwerte falsch, bei allen Kandidaten gleich)",
                    was, wo, ist, einheit, REPORT_CL, soll, einheit));
        }
    }

    // =======================================================================
    // Star-CCM+-Befehle, die seit Jahren gleich sind
    // =======================================================================

    /**
     * [V25] Was beim Vernetzen nachgeholfen hat (null = nichts). Steht dann als
     * netz_ausweg in ERGEBNIS.txt, damit man in der Ergebnistabelle sieht, wie oft.
     */
    private String netzAusweg = null;

    /** [V25] Abstaende der Offset-Operationen, bevor der Ausweg sie veraendert. */
    private Map<OffsetPartsOperation, Double> offsetVorher = null;

    /**
     * Vernetzen. [V25] Mit Ausweg fuer "Auto source mesher does not support
     * vertex-connected source surfaces and prism meshing": Daran scheiterte in
     * den DD-Laeufen v2 und v4 je etwa jede zwanzigste Variante (beide Male
     * INITIAL_0007, 22.11.2026). Die Huellen der Operation Offset (Quelle der
     * Verfeinerung um das Profil) beruehren sich dann vermutlich genau in einem
     * Punkt. Ausweg: den Offset-Abstand leicht aendern (x0,93, dann x1,08) und
     * noch einmal vernetzen. Ein anderer Fehler wird nicht abgefangen.
     */
    private void vernetzen() {
        RuntimeException erster;
        try {
            sim.get(MeshPipelineController.class).generateVolumeMesh();
            return;
        } catch (RuntimeException e) {
            if (!istVertexFehler(e)) {
                throw e;
            }
            erster = e;
        }
        if (offsetVorher == null) {
            offsetVorher = new LinkedHashMap<OffsetPartsOperation, Double>();
            for (MeshOperation op : sim.get(MeshOperationManager.class).getObjects()) {
                if (op instanceof OffsetPartsOperation) {
                    offsetVorher.put((OffsetPartsOperation) op,
                            ((OffsetPartsOperation) op).getDistance().getSIValue());
                }
            }
        }
        if (offsetVorher.isEmpty()) {
            throw erster;
        }
        Units meter = sim.getUnitsManager().getObject("m");
        for (double faktor : new double[] {0.93, 1.08}) {
            for (Map.Entry<OffsetPartsOperation, Double> e : offsetVorher.entrySet()) {
                e.getKey().getDistance().setValueAndUnits(e.getValue() * faktor, meter);
            }
            melde(String.format(Locale.ROOT, "Netz: 'vertex-connected source surfaces' - "
                    + "noch einmal mit Offset-Abstand x%.2f", faktor));
            try {
                sim.get(MeshPipelineController.class).generateVolumeMesh();
                netzAusweg = String.format(Locale.ROOT, "offset_x%.2f", faktor);
                return;
            } catch (RuntimeException e) {
                if (!istVertexFehler(e)) {
                    throw e;
                }
            }
        }
        for (Map.Entry<OffsetPartsOperation, Double> e : offsetVorher.entrySet()) {
            e.getKey().getDistance().setValueAndUnits(e.getValue(), meter);
        }
        throw erster;
    }

    /** [V25] Ist das der Fehler "vertex-connected source surfaces"? Auch in der Ursache. */
    static boolean istVertexFehler(Throwable e) {
        for (Throwable t = e; t != null; t = t.getCause()) {
            String m = String.valueOf(t.getMessage()).toLowerCase(Locale.ROOT);
            if (m.contains("vertex-connected")) {
                return true;
            }
            if (t.getCause() == t) {
                break;
            }
        }
        return false;
    }

    /** [V17] Eine Region mit genau diesem Namen. */
    private Region region(String name) {
        for (Region r : sim.getRegionManager().getRegions()) {
            if (r.getPresentationName().equals(name)) {
                return r;
            }
        }
        throw new IllegalStateException("Region '" + name + "' fehlt, vorhanden: "
                + namen(sim.getRegionManager().getRegions()));
    }

    /**
     * Die Region: "Fluid_Master" - oder, wenn es die nicht gibt, die einzige
     * Region der Simulation (z. B. wenn sie nach dem Aufraeumen "Fluid" heisst).
     */
    private Region region() {
        Collection<Region> alle = sim.getRegionManager().getRegions();
        for (Region r : alle) {
            if (r.getPresentationName().equals(REGION)) {
                return r;
            }
        }
        if (alle.size() == 1) {
            return alle.iterator().next();
        }
        throw new IllegalStateException("Region '" + REGION + "' fehlt, vorhanden: " + namen(alle));
    }

    /**
     * Die Surface Controls namens REGEL_PROFIL - aus der Vernetzung, die das
     * Ergebnis von "Subtract" vernetzt. Gibt es weitere Vernetzungen (z. B.
     * den AOA_1-Pfad der Basis vom 12.11.2026), bleiben deren Regeln
     * unberuehrt; sonst bekaeme deren Regel die Profilflaeche eines
     * anderen Rechengebiets. Findet sich keine solche Vernetzung, gelten
     * alle Regeln dieses Namens (wie bisher).
     */
    private List<CustomMeshControl> profilRegeln() {
        List<CustomMeshControl> regeln = new ArrayList<CustomMeshControl>();
        List<CustomMeshControl> amSubtract = new ArrayList<CustomMeshControl>();
        for (MeshOperation op : sim.get(MeshOperationManager.class).getObjects()) {
            if (!(op instanceof AutoMeshOperation)) {
                continue;
            }
            boolean vernetztSubtract = false;
            for (Object eingang : op.getInputGeometryObjects().getObjects()) {
                if (eingang instanceof NamedObject
                        && ((NamedObject) eingang).getPresentationName().equals(PART_ERGEBNIS)) {
                    vernetztSubtract = true;
                }
            }
            for (CustomMeshControl regel : ((AutoMeshOperation) op).getCustomMeshControls().getObjects()) {
                if (regel.getPresentationName().equals(REGEL_PROFIL)) {
                    regeln.add(regel);
                    if (vernetztSubtract) {
                        amSubtract.add(regel);
                    }
                }
            }
        }
        if (!amSubtract.isEmpty()) {
            return amSubtract;
        }
        if (regeln.isEmpty()) {
            throw new IllegalStateException("keine Netz-Regel '" + REGEL_PROFIL + "' gefunden - das "
                    + "Profil wuerde nur grob vernetzt");
        }
        return regeln;
    }

    /** Pruefen, ob alle Raender der Region nach dem Vernetzen noch da sind. */
    private void raenderPruefen(Region region) {
        List<String> fehlend = new ArrayList<String>();
        for (String name : RAENDER) {
            Boundary rand = null;
            try {
                rand = region.getBoundaryManager().getBoundary(name);
            } catch (Exception keinerDa) {
                rand = null;
            }
            if (rand == null) {
                fehlend.add(name);
            }
        }
        if (!fehlend.isEmpty()) {
            throw new IllegalStateException("nach dem Vernetzen fehlen in "
                    + region.getPresentationName() + " die Raender " + fehlend);
        }
        if (region.getBoundaryManager().getBoundary(RAND_AIRFOIL)
                .getPartSurfaceGroup().getObjects().isEmpty()) {
            throw new IllegalStateException("Rand " + RAND_AIRFOIL + " in "
                    + region.getPresentationName()
                    + " ist leer - das Profil haengt an keinem Rand, Cl waere 0");
        }
        melde("alle Raender vorhanden (" + region.getPresentationName() + ")");
    }

    /**
     * [V18] Zellen einer Region zaehlen - mit einem Element-Count-Report,
     * der gleich wieder entfernt wird. Geht das nicht, gibt es NaN (die Zahl
     * ist nur zur Kontrolle da).
     */
    private double zellenZaehlen(Region region) {
        ElementCountReport zaehler = null;
        try {
            zaehler = sim.getReportManager().createReport(ElementCountReport.class);
            zaehler.setPresentationName("FSE Zellen");
            List<Region> nur = new ArrayList<Region>();
            nur.add(region);
            zaehler.getParts().setObjects(nur);
            return zaehler.getReportMonitorValue();
        } catch (RuntimeException nichtZaehlbar) {
            melde("Hinweis: Zellen in " + region.getPresentationName() + " nicht zaehlbar ("
                    + nichtZaehlbar.getMessage() + ")");
            return Double.NaN;
        } finally {
            if (zaehler != null) {
                sim.getReportManager().removeObjects(zaehler);
            }
        }
    }

    private double reportWert(String name) {
        Report report = sim.getReportManager().getReport(name);
        return report.getReportMonitorValue();
    }

    /**
     * Den Verlauf eines Monitors als CSV in den Kandidatenordner schreiben.
     * Der erste Plot aus der Namensliste, den es gibt, wird genommen.
     */
    private void plotExportieren(String[] plotNamen, File ziel) {
        StarPlot plot = null;
        for (String name : plotNamen) {
            try {
                plot = sim.getPlotManager().getPlot(name);
            } catch (Exception keinerDa) {
                plot = null;
            }
            if (plot != null) {
                break;
            }
        }
        if (plot == null) {
            throw new IllegalStateException("keinen der Plots "
                    + java.util.Arrays.toString(plotNamen) + " gefunden");
        }
        plot.export(resolvePath(ziel.getAbsolutePath()), ",");
    }

    /**
     * [V18] Den Verlauf einer Kette schreiben: aus ihrem Plot - und wenn der
     * fehlt oder nichts liefert, direkt aus dem Monitor. (Die Plots der
     * Kopien sind von der aelteren Art "Monitor Plot"; Star-CCM+ 2606 nennt
     * sie "Legacy plots".)
     */
    private void verlaufExportieren(String[] plotNamen, String monitorName, File ziel) {
        String warum;
        try {
            plotExportieren(plotNamen, ziel);
            if (ziel.isFile() && Statistik.lesCsv(ziel).length > 0) {
                return;
            }
            warum = "Plot liefert keine Zahlen";
        } catch (Exception plotGehtNicht) {
            warum = String.valueOf(plotGehtNicht.getMessage());
        }
        melde("Hinweis: Verlauf aus dem Monitor '" + monitorName + "' statt aus dem Plot (" + warum + ")");
        Monitor monitor = sim.getMonitorManager().getMonitor(monitorName);
        monitor.export(resolvePath(ziel.getAbsolutePath()));
    }

    /**
     * [V23] Residuen exportieren (Wunsch Phi, 19.11.2026). Sucht den
     * Residuenplot der Basis (Typ ResidualPlot, sonst nach Namen), schreibt
     * residuen.csv in den Kandidatenordner und Bilder/Residuen/residuen.png.
     * In ERGEBNIS.txt: residuum_<gleichung> (letzter Wert je Gleichung),
     * residuum_max und residuum_max_name. Fehler werden nur gemeldet - eine
     * fehlende Residuen-Datei soll keinen Kandidaten kosten.
     * Rueckgabe: groesstes Endresiduum oder NaN.
     */
    private double residuenExportieren(File ordner, Ergebnis ergebnis) {
        StarPlot plot = null;
        try {
            for (StarPlot p : sim.getPlotManager().getPlots()) {
                if (p instanceof ResidualPlot) {
                    plot = p;
                    break;
                }
            }
            for (int i = 0; plot == null && i < RESIDUEN_PLOTS.length; i++) {
                try {
                    plot = sim.getPlotManager().getPlot(RESIDUEN_PLOTS[i]);
                } catch (Exception keinerDa) {
                    plot = null;
                }
            }
        } catch (Exception fehler) {
            melde("Hinweis: Residuenplot nicht lesbar - " + fehler.getMessage());
            return Double.NaN;
        }
        if (plot == null) {
            melde("Hinweis: kein Residuenplot in der Basis - keine Residuen abgelegt");
            ergebnis.setze("residuen", "fehlen");
            return Double.NaN;
        }
        double max = Double.NaN;
        try {
            File csv = new File(ordner, RESIDUEN_DATEI);
            plot.export(resolvePath(csv.getAbsolutePath()), ",");
            Map<String, Double> ende = Statistik.letzteWerte(csv);
            String maxName = "";
            for (Map.Entry<String, Double> e : ende.entrySet()) {
                ergebnis.setze("residuum_" + Statistik.kurzname(e.getKey()), e.getValue());
                if (Double.isNaN(max) || e.getValue() > max) {
                    max = e.getValue();
                    maxName = Statistik.kurzname(e.getKey());
                }
            }
            if (!ende.isEmpty()) {
                ergebnis.setze("residuum_max", max);
                ergebnis.setze("residuum_max_name", maxName);
            }
            ergebnis.setze("residuen", ende.isEmpty() ? "leer" : "ok");
            melde(String.format(Locale.ROOT, "Residuen: %d Gleichungen, groesstes Endresiduum %.3g (%s)",
                    ende.size(), max, maxName));
        } catch (Exception fehler) {
            melde("Hinweis: Residuen liessen sich nicht exportieren - " + fehler.getMessage());
            ergebnis.setze("residuen", "fehler");
        }
        try {
            File bildOrdner = new File(new File(ordner, BILDER_ORDNER), RESIDUEN_ORDNER);
            if (!bildOrdner.isDirectory() && !bildOrdner.mkdirs()) {
                throw new IOException("Ordner " + bildOrdner + " liess sich nicht anlegen");
            }
            File bild = new File(bildOrdner, "residuen.png");
            plot.encode(resolvePath(bild.getAbsolutePath()), "png",
                    RESIDUEN_BILD_BREITE, RESIDUEN_BILD_HOEHE);
        } catch (Exception fehler) {
            melde("Hinweis: Residuenbild liess sich nicht schreiben - " + fehler.getMessage());
        }
        return max;
    }

    /** Die Simulation als fall.sim in den Kandidatenordner legen. */
    private void simSpeichern(File ordner) {
        try {
            File fallSim = new File(ordner, SIM_DATEI);
            sim.saveState(fallSim.getAbsolutePath());
            melde("Simulation gespeichert: " + fallSim.getName());
        } catch (Exception fehler) {
            melde("fall.sim liess sich nicht speichern: " + fehler.getMessage());
        }
    }

    // =======================================================================
    // Hilfen ohne Star-CCM+
    // =======================================================================

    private void schritt(String name) {
        schritt = name;
        melde("Schritt " + name);
    }

    private void melde(String text) {
        sim.println("[FSE] " + text);
    }

    private static boolean gleich(Collection<?> a, Collection<?> b) {
        return new HashSet<Object>(a).equals(new HashSet<Object>(b));
    }

    private static String namen(Collection<? extends NamedObject> objekte) {
        List<String> n = new ArrayList<String>();
        for (NamedObject o : objekte) {
            n.add(o.getPresentationName());
        }
        return n.toString();
    }

    /** Die Uebersichtsdatei des Kandidaten - geschrieben vom Python-Werkzeug. */
    static final class Uebergabe {

        /** Die Datei im Ordner, die "anzahl_elemente = ..." enthaelt. */
        static File findeUebersicht(File ordner) throws IOException {
            File[] dateien = ordner.listFiles();
            if (dateien != null) {
                for (File f : dateien) {
                    String n = f.getName().toLowerCase(Locale.ROOT);
                    if (f.isFile() && n.endsWith(".txt") && !n.startsWith("profil")
                            && !n.equals("ergebnis.txt") && !n.equals("herkunft.txt")
                            && lies(f).containsKey("anzahl_elemente")) {
                        return f;
                    }
                }
            }
            throw new IOException("keine Uebersichtsdatei (mit anzahl_elemente) im Ordner");
        }

        /** Schluessel = Wert, Kommentare mit #. */
        static Map<String, String> lies(File datei) throws IOException {
            Map<String, String> werte = new LinkedHashMap<String, String>();
            BufferedReader leser = new BufferedReader(new InputStreamReader(
                    new FileInputStream(datei), StandardCharsets.UTF_8));
            try {
                String zeile;
                while ((zeile = leser.readLine()) != null) {
                    int raute = zeile.indexOf('#');
                    if (raute >= 0) {
                        zeile = zeile.substring(0, raute);
                    }
                    int gleich = zeile.indexOf('=');
                    if (gleich > 0) {
                        werte.put(zeile.substring(0, gleich).trim(),
                                zeile.substring(gleich + 1).trim());
                    }
                }
            } finally {
                leser.close();
            }
            return werte;
        }

        /** [V17] Eine Liste von genau n Zahlen ("1.5 -2 0"). */
        static double[] liste(Map<String, String> werte, String schluessel, int n) {
            String text = werte.get(schluessel);
            if (text == null || text.trim().isEmpty()) {
                throw new IllegalStateException(schluessel + " fehlt in der Uebersicht");
            }
            String[] teile = text.trim().split("\\s+");
            if (teile.length != n) {
                throw new IllegalStateException(schluessel + " hat " + teile.length
                        + " Werte, erwartet " + n);
            }
            double[] zahlen = new double[n];
            for (int i = 0; i < n; i++) {
                try {
                    zahlen[i] = Double.parseDouble(teile[i]);
                } catch (NumberFormatException fehler) {
                    throw new IllegalStateException(schluessel + ": '" + teile[i] + "' ist keine Zahl");
                }
            }
            return zahlen;
        }

        /** Eine Zahl aus der Uebersicht - fehlt sie, mit verstaendlicher Meldung. */
        static double zahl(Map<String, String> werte, String schluessel, String wennFehlt) {
            String text = werte.get(schluessel);
            if (text == null || text.isEmpty()) {
                throw new IllegalStateException(wennFehlt);
            }
            try {
                return Double.parseDouble(text);
            } catch (NumberFormatException fehler) {
                throw new IllegalStateException(schluessel + " = '" + text + "' ist keine Zahl");
            }
        }
    }

    /** Verlauf lesen und auswerten. */
    static final class Statistik {

        /**
         * Liest die CSV, die Star-CCM+ aus einem Plot exportiert: eine
         * Kopfzeile, dann je Zeile "Iteration,Wert". Genommen wird die letzte
         * Spalte jeder Zeile, die sich als Zahl lesen laesst.
         */
        static double[] lesCsv(File datei) throws IOException {
            List<Double> werte = new ArrayList<Double>();
            BufferedReader leser = new BufferedReader(new InputStreamReader(
                    new FileInputStream(datei), StandardCharsets.UTF_8));
            try {
                String zeile;
                while ((zeile = leser.readLine()) != null) {
                    String[] teile = zeile.split("[,;\\t]");
                    if (teile.length < 2) {
                        continue;
                    }
                    try {
                        werte.add(Double.parseDouble(
                                teile[teile.length - 1].trim().replace("\"", "")));
                    } catch (NumberFormatException kopfzeile) {
                        // Kopfzeile oder leeres Feld - ueberspringen
                    }
                }
            } finally {
                leser.close();
            }
            double[] feld = new double[werte.size()];
            for (int i = 0; i < feld.length; i++) {
                feld[i] = werte.get(i);
            }
            return feld;
        }

        /**
         * [V23] Letzter Wert jeder Spalte (ausser Iteration) einer CSV mit
         * mehreren Spalten, z. B. dem Export des Residuenplots:
         * "Iteration","Continuity","X-momentum",... Die Schluessel sind die
         * Spaltenkoepfe ohne Anfuehrungszeichen, in Dateireihenfolge.
         */
        static Map<String, Double> letzteWerte(File datei) throws IOException {
            Map<String, Double> ende = new LinkedHashMap<String, Double>();
            BufferedReader leser = new BufferedReader(new InputStreamReader(
                    new FileInputStream(datei), StandardCharsets.UTF_8));
            try {
                String kopf = leser.readLine();
                if (kopf == null) {
                    return ende;
                }
                String[] namen = kopf.split("[,;\\t]");
                String zeile;
                String[] letzte = null;
                while ((zeile = leser.readLine()) != null) {
                    String[] teile = zeile.split("[,;\\t]");
                    if (teile.length == namen.length && !zeile.trim().isEmpty()) {
                        letzte = teile;
                    }
                }
                if (letzte == null) {
                    return ende;
                }
                for (int i = 1; i < namen.length; i++) {
                    try {
                        ende.put(namen[i].trim().replace("\"", ""),
                                Double.parseDouble(letzte[i].trim().replace("\"", "")));
                    } catch (NumberFormatException leer) {
                        // Spalte ohne Wert in der letzten Zeile - weglassen
                    }
                }
            } finally {
                leser.close();
            }
            return ende;
        }

        /** [V23] "X-momentum" -> "x_momentum", "Tke" -> "tke" (fuer ERGEBNIS.txt). */
        static String kurzname(String name) {
            String s = name.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "_");
            return s.replaceAll("^_+|_+$", "");
        }

        /**
         * [V20] Wie lesCsv, aber mit Iteration: [0] = Iterationen, [1] = Werte.
         * Zeilen ohne zwei Zahlen (Kopfzeile) werden uebersprungen.
         */
        static double[][] lesVerlauf(File datei) throws IOException {
            List<double[]> zeilen = new ArrayList<double[]>();
            BufferedReader leser = new BufferedReader(new InputStreamReader(
                    new FileInputStream(datei), StandardCharsets.UTF_8));
            try {
                String zeile;
                while ((zeile = leser.readLine()) != null) {
                    String[] teile = zeile.split("[,;\\t]");
                    if (teile.length < 2) {
                        continue;
                    }
                    try {
                        double it = Double.parseDouble(teile[0].trim().replace("\"", ""));
                        double w = Double.parseDouble(teile[teile.length - 1].trim().replace("\"", ""));
                        zeilen.add(new double[] {it, w});
                    } catch (NumberFormatException kopfzeile) {
                        // Kopfzeile oder leeres Feld - ueberspringen
                    }
                }
            } finally {
                leser.close();
            }
            double[][] v = new double[2][zeilen.size()];
            for (int i = 0; i < zeilen.size(); i++) {
                v[0][i] = zeilen.get(i)[0];
                v[1][i] = zeilen.get(i)[1];
            }
            return v;
        }

        /**
         * [V20] Werte der letzten 'schritte' Iterationen, je ganzer Iteration
         * einer (zwischen zwei CSV-Zeilen linear eingesetzt). So zaehlt jede
         * Iteration gleich, auch wenn der Export Zeilen auslaesst.
         */
        static double[] letzteSchritte(double[][] verlauf, int schritte) {
            double[] it = verlauf[0];
            double[] w = verlauf[1];
            int n = it.length;
            if (n == 0) {
                return new double[0];
            }
            if (n == 1) {
                return new double[] {w[0]};
            }
            int ende = (int) Math.round(it[n - 1]);
            int anfang = Math.max((int) Math.ceil(it[0]), ende - schritte + 1);
            double[] aus = new double[ende - anfang + 1];
            int j = 0;
            for (int s = anfang; s <= ende; s++) {
                while (j < n - 2 && it[j + 1] < s) {
                    j++;
                }
                double t = it[j + 1] == it[j] ? 0.0 : (s - it[j]) / (it[j + 1] - it[j]);
                t = Math.max(0.0, Math.min(1.0, t));
                aus[s - anfang] = w[j] + t * (w[j + 1] - w[j]);
            }
            return aus;
        }

        static double[] letzte(double[] werte, int anzahl) {
            int n = Math.min(anzahl, werte.length);
            double[] ende = new double[n];
            System.arraycopy(werte, werte.length - n, ende, 0, n);
            return ende;
        }

        static double mittel(double[] werte) {
            double summe = 0.0;
            for (double w : werte) {
                summe += w;
            }
            return werte.length == 0 ? Double.NaN : summe / werte.length;
        }

        /** Standardabweichung durch Betrag des Mittelwerts. */
        static double relativeStreuung(double[] werte) {
            double m = mittel(werte);
            double quadrate = 0.0;
            for (double w : werte) {
                quadrate += (w - m) * (w - m);
            }
            double streuung = Math.sqrt(quadrate / Math.max(1, werte.length));
            return Math.abs(m) < 1e-30 ? Double.POSITIVE_INFINITY : streuung / Math.abs(m);
        }
    }

    /** ERGEBNIS.txt - erst unter anderem Namen schreiben, dann umbenennen. */
    static final class Ergebnis {

        private final File datei;
        private final Map<String, String> werte = new LinkedHashMap<String, String>();

        Ergebnis(File datei) {
            this.datei = datei;
            werte.put("status", "fehler");
            werte.put("grund", "Makro unvollstaendig durchgelaufen");
        }

        void setze(String schluessel, Object wert) {
            if (wert instanceof Double) {
                wert = String.format(Locale.ROOT, "%.6g", (Double) wert);
            }
            werte.put(schluessel, String.valueOf(wert));
        }

        void uebernimm(Map<String, String> quelle, String schluessel) {
            if (quelle.containsKey(schluessel)) {
                werte.put(schluessel, quelle.get(schluessel));
            }
        }

        void ok() {
            werte.put("status", "ok");
            werte.remove("grund");
        }

        /** [V18] Ketten angelegt und vernetzt, aber bewusst nicht gerechnet. */
        void vorbereitet() {
            werte.put("status", "vorbereitet");
            werte.remove("grund");
        }

        void fehler(String grund) {
            werte.put("status", "fehler");
            werte.put("grund", grund.replace('\n', ' ').replace('\r', ' '));
        }

        String status() {
            return werte.get("status");
        }

        String wert(String schluessel) {
            return werte.get(schluessel);
        }

        /**
         * Erst ERGEBNIS.txt.tmp schreiben, dann umbenennen. So sieht das
         * Python-Werkzeug nie eine halb geschriebene Datei.
         */
        void schreibe() throws IOException {
            File zwischen = new File(datei.getPath() + ".tmp");
            Writer schreiber = new OutputStreamWriter(
                    new FileOutputStream(zwischen), StandardCharsets.UTF_8);
            try {
                schreiber.write("# geschrieben von FseFall.java (Star-CCM+)\n");
                // status zuerst - so steht es auch im Python-Werkzeug
                schreiber.write("status = " + werte.get("status") + "\n");
                for (Map.Entry<String, String> e : werte.entrySet()) {
                    if (!e.getKey().equals("status")) {
                        schreiber.write(e.getKey() + " = " + e.getValue() + "\n");
                    }
                }
            } finally {
                schreiber.close();
            }
            if (datei.exists() && !datei.delete()) {
                throw new IOException("alte ERGEBNIS.txt laesst sich nicht ersetzen");
            }
            if (!zwischen.renameTo(datei)) {
                throw new IOException("ERGEBNIS.txt.tmp laesst sich nicht umbenennen");
            }
        }
    }
}
