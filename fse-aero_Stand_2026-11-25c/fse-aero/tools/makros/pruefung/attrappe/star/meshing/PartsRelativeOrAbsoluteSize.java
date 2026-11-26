package star.meshing;
import star.common.Attrappe;
import star.common.ScalarPhysicalQuantity;
import star.common.Units;
/** [V19] Eine Groesse einer Netz-Regel - relativ zur Basisgroesse oder absolut. */
public class PartsRelativeOrAbsoluteSize extends star.base.neo.ClientServerObject {
    public double mm = Double.NaN;
    private boolean absolut = false;
    private final String bezeichnung;
    protected PartsRelativeOrAbsoluteSize(String bezeichnung) { this.bezeichnung = bezeichnung; }
    public RelativeOrAbsoluteOption getRelativeOrAbsoluteOption() { return new RelativeOrAbsoluteOption(this); }
    void absolut() { absolut = true; }
    public void setAbsoluteSize(double wert, Units einheit) {
        if (!absolut) throw new IllegalStateException(bezeichnung + ": erst auf absolut stellen");
        if (einheit == null || !einheit.getPresentationName().equals("m"))
            throw new IllegalArgumentException(bezeichnung + ": Einheit m erwartet");
        mm = 1000.0 * wert;
        Attrappe.merke(String.format(java.util.Locale.ROOT, "%s %.3f mm", bezeichnung, mm));
    }
    /** Der absolute Wert in Metern. */
    public ScalarPhysicalQuantity getAbsoluteSizeValue() { return new ScalarPhysicalQuantity(mm / 1000.0); }
}
