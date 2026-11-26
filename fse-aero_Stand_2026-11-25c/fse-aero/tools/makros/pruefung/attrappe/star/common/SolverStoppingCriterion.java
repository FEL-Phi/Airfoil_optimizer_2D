package star.common;
public class SolverStoppingCriterion extends NamedObject {
    private final SimulationIterator it;
    public SolverStoppingCriterion(String n, SimulationIterator it) { super(n); this.it = it; }
    public boolean getIsSatisfied() { return it.getCurrentIteration() >= 3000; }
    /** [V19] "Enabled" des Kriteriums. */
    private boolean benutzt = true;
    public boolean getIsUsed() { return benutzt; }
    public void setIsUsed(boolean b) { benutzt = b; Attrappe.merke("kriterium_" + (b ? "an " : "aus ") + getPresentationName()); }
}
