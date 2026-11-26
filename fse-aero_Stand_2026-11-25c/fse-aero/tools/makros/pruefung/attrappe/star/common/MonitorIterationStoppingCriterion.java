package star.common;
import star.base.report.Monitor;
/** [V18] Abbruchkriterium an einem Monitor (Standardabweichung ueber n Schritte). */
public class MonitorIterationStoppingCriterion extends SolverStoppingCriterion {
    private Monitor monitor;
    public double stdAbw = 0.0;
    public int schritte = 0;
    public MonitorIterationStoppingCriterion(String n, SimulationIterator it, Monitor m) { super(n, it); monitor = m; }
    public Monitor getMonitor() { return monitor; }
    public void setMonitor(Monitor m) { monitor = m; Attrappe.merke("kriterium_monitor " + getPresentationName() + " -> " + m); }
    /** Kopiert Schwelle und Schrittzahl - und den Monitor der Vorlage gleich mit. */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        MonitorIterationStoppingCriterion v = (MonitorIterationStoppingCriterion) vorlage;
        stdAbw = v.stdAbw; schritte = v.schritte; monitor = v.monitor;
    }
}
