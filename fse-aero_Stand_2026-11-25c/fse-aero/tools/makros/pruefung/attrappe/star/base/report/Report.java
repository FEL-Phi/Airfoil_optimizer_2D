package star.base.report;
import star.common.NamedObject;
public class Report extends NamedObject {
    protected double wert;
    public Report(String n, double w) { super(n); wert = w; }
    public double getReportMonitorValue() { return wert; }
    /** [V18] Monitor zu diesem Report ("Create Monitor from Report"). */
    public ReportMonitor createMonitor() {
        ReportMonitor m = new ReportMonitor(this);
        ReportManager.MONITORE.add(m);
        star.common.Attrappe.merke("monitor_anlegen " + m.getPresentationName());
        return m;
    }
}
