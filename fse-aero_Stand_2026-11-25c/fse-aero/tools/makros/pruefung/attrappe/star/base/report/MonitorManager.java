package star.base.report;
/** [V18] Monitore nach Namen - nur die vom Makro angelegten. */
public class MonitorManager {
    public Monitor getMonitor(String name) {
        for (ReportMonitor m : ReportManager.MONITORE) if (m.getPresentationName().equals(name)) return m;
        throw new IllegalArgumentException("kein Monitor " + name);
    }
}
