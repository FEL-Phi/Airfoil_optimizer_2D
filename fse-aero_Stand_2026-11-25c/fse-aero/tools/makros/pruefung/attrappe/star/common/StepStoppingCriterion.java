package star.common;
/** [V19] Das Kriterium "Maximum Steps". */
public class StepStoppingCriterion extends SolverStoppingCriterion {
    private int schritte = 1500;
    public StepStoppingCriterion(String n, SimulationIterator it) { super(n, it); }
    public int getMaximumNumberSteps() { return schritte; }
    public void setMaximumNumberSteps(int n) {
        if (n < 1) throw new IllegalArgumentException("Maximum Steps: " + n);
        schritte = n; Attrappe.merke("max_schritte " + n);
    }
}
