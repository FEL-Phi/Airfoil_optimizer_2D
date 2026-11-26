package star.prismmesher;
/** Eine Prozent-Einstellung der Wandschichten: selbst eine Zahl mit Einheit, 0 bis 100. */
abstract class Prozent extends star.common.ScalarPhysicalQuantity {
    private final String was;
    private double still = Double.NaN;
    Prozent(double w, String was) { super(w, was); this.was = was; }
    void still(double w) { still = w; }
    @Override public double getValue() { return Double.isNaN(still) ? super.getValue() : still; }
    @Override public void setValue(double neu) { still = Double.NaN; super.setValue(neu); }
    @Override protected void pruefen(double neu) {
        if (neu < 0.0 || neu > 100.0) throw new IllegalArgumentException(was + ": " + neu + " liegt nicht zwischen 0 und 100");
    }
}
