package star.base.report;
public class MaxReport extends MinMaxReportBase {
    public MaxReport() { super("Maximum 1", true); }
    /** [V18] Fester Report der Basis (YPlusMax_Master) mit vorgegebenem Wert. */
    public MaxReport(String name, double festwert) { super(name, true); this.festwert = festwert; }
}
