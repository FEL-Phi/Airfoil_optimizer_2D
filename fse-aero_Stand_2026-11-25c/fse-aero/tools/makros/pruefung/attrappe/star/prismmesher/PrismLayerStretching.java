package star.prismmesher;
import star.common.ScalarPhysicalQuantity;
public class PrismLayerStretching extends star.base.neo.ClientServerObject {
    private ScalarPhysicalQuantity streckung;
    private final String regel;
    public PrismLayerStretching(String regel, double w) { this.regel = regel; still(w); }
    void still(double w) { streckung = new ScalarPhysicalQuantity(w, "prism_streckung[" + regel + "]"); }
    public ScalarPhysicalQuantity getStretchingQuantity() { return streckung; }
    /** Ablenkung wie in Star-CCM+: eine Abfrage, die KEINE Zahl mit Einheit liefert. */
    public Object getStretchingInput() { return null; }
}
