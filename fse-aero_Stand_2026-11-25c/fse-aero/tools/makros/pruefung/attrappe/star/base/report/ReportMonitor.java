package star.base.report;
public class ReportMonitor extends Monitor {
    private Report report;
    public ReportMonitor(Report r) { super(r.getPresentationName() + " Monitor"); report = r; }
    public Report getReport() { return report; }
    public void setReport(Report r) { report = r; }
}
