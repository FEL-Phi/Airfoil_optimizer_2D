package star.common;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Locale;

/**
 * [V24] Werte je Flaechenelement eines Randes. Die Attrappe schreibt beim
 * Export zwei Ellipsen (Hauptelement und Flap) mit erfundenen Werten: y+
 * ueberall 0,4, an einer Stelle der Flap-Saugseite 12; auf der hinteren
 * Haelfte der Flap-Saugseite Rueckstroemung (Wandschubspannung entgegen
 * der Sehne).
 */
public class XyzInternalTable extends Table {
    private final List<FieldFunction> felder = new ArrayList<FieldFunction>();
    private final PartGroup parts = new PartGroup();
    private boolean extrahiert;
    public XyzInternalTable() { super("XYZ Internal Table"); }
    public PartGroup getParts() { return parts; }
    public void setFieldFunctions(Collection<? extends FieldFunction> neu) {
        felder.clear(); felder.addAll(neu);
        StringBuilder s = new StringBuilder();
        for (FieldFunction f : neu) s.append(f.getPresentationName()).append(' ');
        Attrappe.merke("tabelle_felder " + s.toString().trim());
    }
    public void extract() { extrahiert = true; Attrappe.merke("tabelle_extrahieren"); }
    public void export(String pfad, String trenner) {
        if (!extrahiert) throw new IllegalStateException("erst extract()");
        Attrappe.merke("tabelle_export " + new File(pfad).getName());
        StringBuilder kopf = new StringBuilder();
        for (int i = 0; i < felder.size(); i++) {
            if (i > 0) kopf.append(trenner);
            String n = felder.get(i).getPresentationName();
            kopf.append(n.startsWith("Centroid") || n.startsWith("WallShear") ? n + (n.startsWith("C") ? " (m)" : " (Pa)") : n);
        }
        try (Writer w = new OutputStreamWriter(new FileOutputStream(pfad), StandardCharsets.UTF_8)) {
            w.write(kopf + "\n");
            // Element 1: Sehne 0,25 m ab x = 0; Element 2 (Flap): Sehne 0,12 m ab x = 0,22, 0,03 m hoeher
            double[][] elemente = {{0.0, 0.0, 0.25, 0.02}, {0.22, 0.03, 0.12, 0.012}};
            for (int e = 0; e < elemente.length; e++) {
                double x0 = elemente[e][0], y0 = elemente[e][1], c = elemente[e][2], d = elemente[e][3];
                int n = 400;
                for (int i = 0; i < n; i++) {
                    double t = 2 * Math.PI * (i + 0.5) / n;
                    double x = x0 + c / 2 * (1 - Math.cos(t));        // 0 = Nase, c = Hinterkante
                    double y = y0 + d / 2 * Math.sin(t);
                    boolean saug = Math.sin(t) < 0;                   // Unterseite = Saugseite (Abtrieb)
                    double xc = (x - x0) / c;
                    double yplus = (e == 1 && saug && Math.abs(xc - 0.1) < 0.01) ? 12.0 : 0.4;
                    // Schubspannung zeigt mit der Stroemung von der Nase zur Hinterkante;
                    // auf der hinteren Flap-Saugseite (x/c > 0,6) dagegen
                    double tx = (e == 1 && saug && xc > 0.6) ? -0.5 : 1.0;
                    double cp = saug ? -2.0 : 0.5;
                    double[] werte = new double[felder.size()];
                    for (int f = 0; f < felder.size(); f++) {
                        String name = felder.get(f).getPresentationName();
                        werte[f] = name.equals("Centroid[0]") ? x : name.equals("Centroid[1]") ? y
                                : name.equals("WallYplus") ? yplus : name.equals("WallShearStress[0]") ? tx
                                : name.equals("WallShearStress[1]") ? 0.0 : cp;
                    }
                    StringBuilder z = new StringBuilder();
                    for (int f = 0; f < werte.length; f++) {
                        if (f > 0) z.append(trenner);
                        z.append(String.format(Locale.ROOT, "%.6g", werte[f]));
                    }
                    w.write(z + "\n");
                }
            }
        } catch (java.io.IOException fehler) {
            throw new IllegalStateException(fehler.getMessage());
        }
    }
}
