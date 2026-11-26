package star.common;
import java.io.FileWriter;
import java.io.IOException;
import java.util.Locale;
public class StarPlot extends NamedObject {
    public StarPlot(String n) { super(n); }
    /** Schreibt einen erfundenen Verlauf: 1350 Schritte, gegen einen Endwert. */
    public void export(String pfad, String trenner) {
        String s = Attrappe.szenario();
        boolean cl = getPresentationName().startsWith("Cl");
        double ende = cl ? -1.2 : 0.085;
        // Ketten des Sweeps: AOA_1 weniger, AOA_2 mehr Abtrieb als Master
        if (getPresentationName().contains("_AOA_1 ")) ende = cl ? -1.1 : 0.080;
        if (getPresentationName().contains("_AOA_2 ")) ende = cl ? -1.35 : 0.095;
        // [V18] kopierte Ketten: AOA_01 weniger, AOA_02 (0 Grad) wie die Vorlage, AOA_03 mehr
        if (getPresentationName().contains("_AOA_01 ")) ende = cl ? -1.1 : 0.080;
        if (getPresentationName().contains("_AOA_03 ")) ende = cl ? -1.35 : 0.095;
        if (getPresentationName().contains("_AOA_02 ") && s.equals("kopie_anders")) ende = cl ? -1.224 : 0.085;
        boolean leer = s.equals("plot_leer") && getPresentationName().endsWith(" Plot")
                && getPresentationName().contains("_AOA_0");
        if (s.equals("einheit") && cl) ende = -1200.0;
        int n = s.equals("notbremse") ? 3000 : 1350;
        try {
            FileWriter w = new FileWriter(pfad);
            w.write("\"Iteration\",\"" + getPresentationName() + "\"\n");
            for (int i = 1; i <= (leer ? 0 : n); i++) {
                // [V20] Export, der Zeilen auslaesst (wie Star-CCM+ bei langen Verlaeufen)
                if (s.equals("luecken") && i % 3 != 0 && i < n) continue;
                double wert = ende * (1.0 - Math.exp(-i / 150.0));
                if (s.equals("flattern")) wert += 0.3 * ende * Math.sin(i / 3.0);
                if (s.equals("notbremse")) wert += 0.002 * ende * Math.sin(i / 7.0);
                w.write(String.format(Locale.ROOT, "%d%s%.8f%n", i, trenner, wert));
            }
            w.close();
        } catch (IOException e) { throw new RuntimeException(e); }
    }
    /** [V23] Bild des Plots (Attrappe: eine kleine Datei, damit es sie gibt). */
    public void encode(String pfad, String format, int breite, int hoehe) {
        Attrappe.merke("plot_bild " + getPresentationName() + " " + breite + "x" + hoehe);
        try {
            FileWriter w = new FileWriter(pfad);
            w.write("PNG " + getPresentationName());
            w.close();
        } catch (IOException e) { throw new RuntimeException(e); }
    }
}
