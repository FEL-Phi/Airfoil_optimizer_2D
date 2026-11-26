package star.base.report;
import star.common.Attrappe;
import star.common.PartGroup;
import star.common.Region;
/**
 * [V18] Zellen zaehlen. Die Attrappe gibt jeder Region mit Profil 175000
 * Zellen; im Szenario "altes_netz" steckt in kopierten Regionen noch das
 * Netz der Vorlage (doppelt so viele).
 */
public class ElementCountReport extends Report {
    private final PartGroup teile = new PartGroup();
    public ElementCountReport() { super("Element Count 1", 0.0); }
    public PartGroup getParts() { return teile; }
    @Override public double getReportMonitorValue() {
        if (teile.objekte.isEmpty()) throw new IllegalStateException("Zellen zaehlen ohne Region");
        Region r = (Region) teile.objekte.get(0);
        boolean kopie = r.getPresentationName().contains("_AOA_");
        return kopie && Attrappe.szenario().equals("altes_netz") ? 350000 : 175000;
    }
}
