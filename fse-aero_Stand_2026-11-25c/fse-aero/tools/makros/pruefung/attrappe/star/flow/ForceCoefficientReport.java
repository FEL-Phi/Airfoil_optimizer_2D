package star.flow;
import star.base.report.Report;
import star.common.PartGroup;
import star.common.ScalarPhysicalQuantity;
import star.common.VectorPhysicalQuantity;
/** Cl und Cd - mit Bezugswerten, Richtung und den gemessenen Raendern. */
public class ForceCoefficientReport extends Report {
    private final PartGroup teile = new PartGroup();
    private double[] richtung;
    private double v, rho, flaeche;
    public ForceCoefficientReport(String name, double wert, double[] richtung, double v, double rho,
                                  double flaeche, Object... raender) {
        super(name, wert);
        this.richtung = richtung; this.v = v; this.rho = rho; this.flaeche = flaeche;
        teile.setObjects(raender);
    }
    /** [V18] Leerer Report, wie ihn "New Report" anlegt - Einstellungen kommen mit copyProperties. */
    public ForceCoefficientReport() {
        super("Force Coefficient 1", 0.0);
        richtung = new double[] {1, 0, 0}; v = 1.0; rho = 1.0; flaeche = 1.0;
    }
    /** Richtung, Bezugswerte UND die Raender der Vorlage - die Kopie misst also erst noch am alten Rand. */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        ForceCoefficientReport q = (ForceCoefficientReport) vorlage;
        richtung = q.richtung.clone(); v = q.v; rho = q.rho; flaeche = q.flaeche; wert = q.wert;
        teile.objekte.clear(); teile.objekte.addAll(q.teile.objekte);
        star.common.Attrappe.merke("eigenschaften " + getPresentationName() + " <- " + vorlage);
    }
    public VectorPhysicalQuantity getDirection() { return new VectorPhysicalQuantity(richtung); }
    public ScalarPhysicalQuantity getReferenceVelocity() { return new ScalarPhysicalQuantity(v); }
    public ScalarPhysicalQuantity getReferenceDensity() { return new ScalarPhysicalQuantity(rho); }
    public ScalarPhysicalQuantity getReferenceArea() { return new ScalarPhysicalQuantity(flaeche); }
    public PartGroup getParts() { return teile; }
}
