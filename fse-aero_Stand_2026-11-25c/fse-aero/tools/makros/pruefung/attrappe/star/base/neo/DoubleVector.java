package star.base.neo;
public class DoubleVector extends java.util.Vector<Double> {
    public DoubleVector(double[] werte) { for (double w : werte) add(w); }
    public double getComponent(int i) { return get(i); }
}
