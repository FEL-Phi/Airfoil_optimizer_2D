package star.prismmesher;
import star.common.IntegerValue;
public class NumPrismLayers extends star.base.neo.ClientServerObject {
    private IntegerValue anzahl;
    private final String regel;
    public NumPrismLayers(String regel, int n) { this.regel = regel; still(n); }
    void still(int n) { anzahl = new IntegerValue(n, "prism_schichten[" + regel + "]"); }
    /** In Star-CCM+ 2606 heisst die Abfrage so; das Makro verlaesst sich nicht auf den Namen. */
    public IntegerValue getNumLayersValue() { return anzahl; }
    /** Ablenkung: liefert keine Zahl - das Makro darf sie nicht mit der Anzahl verwechseln. */
    public String getNumLayersDefinition() { return String.valueOf(anzahl.getValue()); }
}
