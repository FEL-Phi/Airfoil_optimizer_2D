package star.base.report;
import star.common.Attrappe;
import star.common.FieldFunction;
import star.common.PartGroup;
import star.common.Units;
import star.common.Boundary;
/**
 * Minimum/Maximum eines Flaechenmittelpunkts am Profilrand - fuer die
 * Hoehenkontrolle und die Bildausschnitte. Profil der Attrappe: x 5,0 bis
 * 5,4 m, y vom tiefsten Punkt bis 60 mm darueber.
 */
public abstract class MinMaxReportBase extends Report {
    private FieldFunction feld;
    private final PartGroup teile = new PartGroup();
    private Units einheit;
    private final boolean groesster;
    /** [V18] Reports der Basis (Cp Min, y+) liefern einen festen Wert; null = Messung am Rand. */
    protected Double festwert = null;
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        MinMaxReportBase v = (MinMaxReportBase) vorlage;
        feld = v.feld; einheit = v.einheit; festwert = v.festwert;
        teile.objekte.clear(); teile.objekte.addAll(v.teile.objekte);
        Attrappe.merke("eigenschaften " + getPresentationName() + " <- " + vorlage);
    }
    protected MinMaxReportBase(String name, boolean groesster) { super(name, 0.0); this.groesster = groesster; }
    public void setFieldFunction(FieldFunction f) { feld = f; Attrappe.merke("messung " + f + (groesster ? " max" : " min")); }
    public PartGroup getParts() { return teile; }
    public void setUnits(Units u) { einheit = u; }
    @Override public double getReportMonitorValue() {
        if (festwert != null) return festwert;
        if (feld == null || !feld.getPresentationName().startsWith("Centroid["))
            throw new IllegalStateException("Messung braucht Centroid[i], nicht " + feld);
        if (teile.objekte.isEmpty()) throw new IllegalStateException("Messung ohne Rand");
        if (einheit == null || !einheit.getPresentationName().equals("m"))
            throw new IllegalStateException("Messung ohne Einheit m");
        boolean y = feld.getPresentationName().equals("Centroid[1]");
        double tief = Attrappe.tiefsterPunktM;
        Object rand = teile.objekte.get(0);
        if (rand instanceof Boundary) {
            Double t = Attrappe.TIEFSTER_JE_REGION.get(((Boundary) rand).getRegion().getPresentationName());
            if (t != null) tief = t;
        }
        if (y) return groesster ? tief + 0.06 : tief;
        return groesster ? 5.4 : 5.0;
    }
}
