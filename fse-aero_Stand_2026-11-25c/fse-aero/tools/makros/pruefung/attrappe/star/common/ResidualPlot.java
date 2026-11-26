package star.common;
import java.io.FileWriter;
import java.io.IOException;
import java.util.Locale;
/** [V23] Residuenplot: mehrere Spalten, fallen ueber die Iterationen. */
public class ResidualPlot extends StarPlot {
    public ResidualPlot(String n) { super(n); }
    @Override
    public void export(String pfad, String trenner) {
        Attrappe.merke("residuen_export " + getPresentationName());
        String[] namen = {"Continuity", "X-momentum", "Y-momentum", "Tke", "Sdr"};
        double[] ende = {2.0e-5, 4.0e-6, 6.0e-6, 3.0e-4, 1.5e-3};
        try {
            FileWriter w = new FileWriter(pfad);
            w.write("\"Iteration\"");
            for (String n : namen) w.write(trenner + "\"" + n + "\"");
            w.write("\n");
            for (int i = 1; i <= 1350; i++) {
                w.write(Integer.toString(i));
                for (int k = 0; k < namen.length; k++) {
                    double wert = ende[k] + (1.0 - ende[k]) * Math.exp(-i / 120.0);
                    w.write(String.format(Locale.ROOT, "%s%.6e", trenner, wert));
                }
                w.write("\n");
            }
            w.close();
        } catch (IOException e) { throw new RuntimeException(e); }
    }
}
