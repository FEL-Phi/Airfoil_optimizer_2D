package star.common;
public class SimulationIterator {
    private int iteration = 0;
    public void run() {
        Attrappe.merke("rechnen");
        iteration = Attrappe.szenario().equals("notbremse") ? 3000 : 1350;
    }
    public int getCurrentIteration() { return iteration; }
}
