package star.base.report;
import star.common.NamedObject;
/** [V18] Monitor - zeichnet einen Report je Schritt auf. */
public class Monitor extends NamedObject {
    public Monitor(String n) { super(n); }
    /** Den Verlauf als CSV schreiben - dieselben Zahlen wie der Plot dazu. */
    public void export(String pfad) {
        star.common.Attrappe.merke("monitor_export " + getPresentationName());
        new star.common.StarPlot(getPresentationName() + " ").export(pfad, ",");
    }
}
