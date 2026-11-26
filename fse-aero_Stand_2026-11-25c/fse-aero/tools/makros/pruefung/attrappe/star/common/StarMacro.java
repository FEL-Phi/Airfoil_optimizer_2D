package star.common;
public abstract class StarMacro {
    private static final Simulation SIM = new Simulation();
    public abstract void execute();
    public Simulation getActiveSimulation() { return SIM; }
    public String resolvePath(String pfad) { return pfad; }
}
