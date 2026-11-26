package star.common;
public class ConstantScalarProfileMethod extends ProfileMethod {
    private final double wert;
    public ConstantScalarProfileMethod(double wert) { this.wert = wert; }
    public ScalarPhysicalQuantity getQuantity() { return new ScalarPhysicalQuantity(wert); }
}
