package star.common;

import java.util.Locale;
import star.base.neo.DoubleVector;

public class Coordinate {
    private double[] wert;
    private final String bezeichnung;
    public Coordinate(double x, double y, double z) { this("translate", x, y, z); }
    public Coordinate(String bezeichnung, double x, double y, double z) {
        this.bezeichnung = bezeichnung; wert = new double[] {x, y, z};
    }
    public DoubleVector getSIValue() { return new DoubleVector(wert.clone()); }
    public void setCoordinate(Units a, Units b, Units c, DoubleVector v) {
        for (Units u : new Units[] {a, b, c})
            if (!u.getPresentationName().equals("m")) throw new IllegalArgumentException("Einheit " + u + " - die Attrappe erwartet m");
        wert = new double[] {v.getComponent(0), v.getComponent(1), v.getComponent(2)};
        Attrappe.merke(String.format(Locale.ROOT, "%s (%.4f, %.4f, %.4f)", bezeichnung, wert[0], wert[1], wert[2]));
    }
    public void setComponents(double x, double y, double z) {
        wert = new double[] {x, y, z};
        Attrappe.merke(String.format(Locale.ROOT, "%s (%.4f, %.4f, %.4f)", bezeichnung, x, y, z));
    }
    public double[] werte() { return wert.clone(); }
}
