package star.vis;
import star.common.PartGroup;
/** [V21] Eine Darstellung mit Eingangs-Teilen (Region, Raender, ...). */
public class Displayer extends DisplayerBase {
    private final PartGroup teile = new PartGroup();
    public Displayer(String n) { super(n); }
    public PartGroup getInputParts() { return teile; }
}
