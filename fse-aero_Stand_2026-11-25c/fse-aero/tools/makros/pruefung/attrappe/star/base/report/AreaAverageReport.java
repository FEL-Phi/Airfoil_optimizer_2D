package star.base.report;
import star.common.Attrappe;
import star.common.FieldFunction;
import star.common.PartGroup;
import star.common.UserFieldFunction;
/** Flaechenmittel. Szenario "abgeloest": 28 % Rueckstroemung, sonst 3 %. */
public class AreaAverageReport extends Report {
    private FieldFunction feld;
    private final PartGroup teile = new PartGroup();
    public AreaAverageReport() { super("Surface Average 1", 0.0); }
    public void setFieldFunction(FieldFunction f) { feld = f; }
    public PartGroup getParts() { return teile; }
    @Override public double getReportMonitorValue() {
        if (!(feld instanceof UserFieldFunction)
                || !((UserFieldFunction) feld).formel.contains("$$WallShearStress[0]"))
            throw new IllegalStateException("Flaechenmittel ohne Wandschubspannung: " + feld);
        if (teile.objekte.isEmpty()) throw new IllegalStateException("Flaechenmittel ohne Rand");
        if (Attrappe.szenario().equals("rueck_kaputt")) throw new IllegalStateException("WallShearStress unbekannt");
        return Attrappe.szenario().equals("abgeloest") ? 0.28 : 0.03;
    }
}
