package star.common;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.base.report.ReportManager;
import star.base.report.ReportMonitor;
public class SolverStoppingCriterionManager {
    private final SimulationIterator it;
    /** [V18] Die Kriterien der Basis v1 und die vom Makro angelegten. */
    public final List<SolverStoppingCriterion> alle = new ArrayList<SolverStoppingCriterion>();
    private boolean gefuellt = false;
    public ReportManager reports;
    /** [V20] Immer dasselbe "Maximum Steps" - wie in Star, wo es nur eines gibt. */
    private StepStoppingCriterion grenze;
    public SolverStoppingCriterionManager(SimulationIterator it) { this.it = it; }
    public SolverStoppingCriterion getSolverStoppingCriterion(String name) {
        if (!name.equals("Maximum Steps")) throw new IllegalArgumentException("kein Kriterium " + name);
        if (grenze == null) grenze = new StepStoppingCriterion(name, it);
        return grenze;
    }
    /** Basis v1: Cl und Cd je ein Kriterium (Standardabweichung, 200 Schritte) und "Maximum Steps". */
    public Collection<SolverStoppingCriterion> getObjects() {
        if (!gefuellt && Attrappe.basisV1()) {
            gefuellt = true;
            String[][] basis = {{"Cl", "0.001"}, {"Cd", "0.0001"}};
            for (int i = basis.length - 1; i >= 0; i--) {
                ReportMonitor m = new ReportMonitor(reports.getReport(basis[i][0] + "_Master"));
                m.attrappeName(basis[i][0] + " Monitor");
                MonitorIterationStoppingCriterion k =
                        new MonitorIterationStoppingCriterion(basis[i][0] + " Monitor Criterion", it, m);
                k.stdAbw = Double.parseDouble(basis[i][1]); k.schritte = 200;
                alle.add(0, k);
            }
            alle.add(getSolverStoppingCriterion("Maximum Steps"));
        }
        return new ArrayList<SolverStoppingCriterion>(alle);
    }
    public MonitorIterationStoppingCriterion createIterationStoppingCriterion(star.base.report.Monitor m) {
        getObjects();
        MonitorIterationStoppingCriterion k =
                new MonitorIterationStoppingCriterion(m.getPresentationName() + " Criterion", it, m);
        alle.add(k);
        Attrappe.merke("kriterium_anlegen " + m);
        return k;
    }
}
