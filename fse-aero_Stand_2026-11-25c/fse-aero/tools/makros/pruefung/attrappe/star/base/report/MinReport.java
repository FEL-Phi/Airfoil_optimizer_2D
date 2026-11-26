package star.base.report;
public class MinReport extends MinMaxReportBase {
    public MinReport() { super("Minimum 1", false); }
    /** [V18] Fester Report der Basis (CpMin_Master) mit vorgegebenem Wert. */
    public MinReport(String name, double festwert) { super(name, false); this.festwert = festwert; }
}
