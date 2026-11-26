package star.flow;
import star.common.FieldFunction;
import star.common.ScalarPhysicalQuantity;
public class PressureCoefficientFunction extends FieldFunction {
    private final ScalarPhysicalQuantity v, rho;
    public PressureCoefficientFunction(double v, double rho) {
        super("Pressure Coefficient");
        this.v = new ScalarPhysicalQuantity(v); this.rho = new ScalarPhysicalQuantity(rho);
    }
    public ScalarPhysicalQuantity getReferenceVelocity() { return v; }
    public ScalarPhysicalQuantity getReferenceDensity() { return rho; }
}
