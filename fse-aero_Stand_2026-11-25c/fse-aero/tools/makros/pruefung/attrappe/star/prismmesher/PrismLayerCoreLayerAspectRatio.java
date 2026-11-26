package star.prismmesher;
/** [V19] "Near Core Layer Aspect Ratio": 0 = aus. Selbst eine Zahl mit Einheit. */
public class PrismLayerCoreLayerAspectRatio extends star.common.ScalarPhysicalQuantity {
    private double still = Double.NaN;
    public PrismLayerCoreLayerAspectRatio(String regel) { super(0.0, "prism_kernverhaeltnis[" + regel + "]"); }
    void still(double w) { still = w; }
    @Override public double getValue() { return Double.isNaN(still) ? super.getValue() : still; }
    @Override public void setValue(double neu) { still = Double.NaN; super.setValue(neu); }
    @Override protected void pruefen(double neu) {
        if (neu < 0.0) throw new IllegalArgumentException("Near Core Layer Aspect Ratio: " + neu);
    }
}
