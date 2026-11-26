package star.common;

import java.util.ArrayList;
import java.util.List;

/**
 * NUR ZUM PRUEFEN OHNE STAR-CCM+. Nicht in NetBeans einbinden!
 *
 * Haelt den Zustand der vorgetaeuschten Simulation und das Protokoll, in
 * welcher Reihenfolge das Makro was aufgerufen hat. Das Szenario kommt aus
 * der Systemeigenschaft "szenario". Nachgebildet ist die LEERE Basis-Sim des
 * Teams (11.11.2026): kein Profil, Operation "Transform" mit "Translate",
 * Region "Fluid_Master", Netz-Regel "Airfoil".
 */
public final class Attrappe {
    public static final List<String> AUFRUFE = new ArrayList<String>();
    /** Tiefster Punkt des Profils nach dem letzten Vernetzen, in Metern. */
    public static double tiefsterPunktM = Double.NaN;
    public static String szenario() { return System.getProperty("szenario", "ok"); }
    /** Wie weit das Profil unter seine Nase durchhaengt (aus der Uebersicht). */
    public static double durchhangM() {
        return Double.parseDouble(System.getProperty("durchhang_mm", "25")) / 1000.0;
    }
    public static void merke(String was) { AUFRUFE.add(was); }
    /**
     * Die neue Basis "2D_Basis_Frontfluegel_v1" (15.11.2026) nachbilden
     * (-Dbasis=v1): Operationen und Reports enden auf _Master, der
     * Ergebnis-Part von Subtract_Master heisst weiter "Subtract".
     */
    public static boolean basisV1() { return "v1".equals(System.getProperty("basis", "")); }
    /** Name einer Operation der Master-Kette, passend zur nachgebildeten Basis. */
    public static String master(String alt) { return basisV1() ? alt + "_Master" : alt; }
    /** Tiefster Punkt je Region (Ketten des Anstellwinkel-Sweeps), in Metern. */
    public static final java.util.Map<String, Double> TIEFSTER_JE_REGION = new java.util.HashMap<String, Double>();
    /** Szenarien mit Winkel-Ketten: "sweep..." - so viele Ketten AOA_k hat die Basis. */
    public static int anzahlKetten() {
        String s = szenario();
        if (!s.startsWith("sweep")) return 0;
        return s.equals("sweep_zu_wenig") ? 1 : 2;
    }
    /** Durchhang der gedrehten Kopie unter ihre Nase je Kette (Test liefert ihn, mm). */
    public static double durchhangKetteM(int k) {
        String[] teile = System.getProperty("durchhang_ketten_mm", "").trim().split("\\s+");
        if (k - 1 < teile.length && !teile[k - 1].isEmpty()) return Double.parseDouble(teile[k - 1]) / 1000.0;
        return durchhangM();
    }
    private Attrappe() {}
}
