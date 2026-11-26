package star.meshing;
import star.common.ScalarPhysicalQuantity;
/** [V19] "Surface Proximity" einer Regel: wie viele Zellen in einen engen Spalt sollen. */
public class SurfaceProximity extends star.base.neo.ClientServerObject {
    public double punkte = 2.0;
    public final String regel;
    private final ScalarPhysicalQuantity untergrenze;
    public SurfaceProximity(String regel) {
        this.regel = regel;
        untergrenze = new ScalarPhysicalQuantity(0.0, "naehe_untergrenze[" + regel + "]");
    }
    public double getNumPointsInGap() { return punkte; }
    public void setNumPointsInGap(double n) {
        if (n < 1.0) throw new IllegalArgumentException("# Points in Gap: " + n);
        punkte = n; star.common.Attrappe.merke("naehe_punkte[" + regel + "] " + n);
    }
    /** Search Floor - kleiner als das wird durch die Naehe nichts. */
    public ScalarPhysicalQuantity getFloor() { return untergrenze; }
}
