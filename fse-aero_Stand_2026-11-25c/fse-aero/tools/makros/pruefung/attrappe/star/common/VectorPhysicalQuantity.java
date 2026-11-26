package star.common;
import star.base.neo.DoubleVector;
public class VectorPhysicalQuantity {
    private final double[] werte;
    public VectorPhysicalQuantity(double... werte) { this.werte = werte; }
    public DoubleVector getInternalVector() { return new DoubleVector(werte); }
}
