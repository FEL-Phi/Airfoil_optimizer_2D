package star.meshing;
import java.util.ArrayList;
import java.util.List;
import star.common.Attrappe;
public class SubtractPartsOperation extends MeshOperation {
    public final GeometryObjectGroup eingaenge = new GeometryObjectGroup("subtract_eingaenge");
    public MeshPart ziel;
    /** Der Ergebnis-Part "Subtract" - seine Flaechen heissen "<Part>.<Flaeche>". */
    public final MeshPart ergebnis;
    /** Die Master-Kette: im Protokoll "subtract_...", egal wie die Operation heisst. */
    private final boolean master;
    public SubtractPartsOperation() { this(Attrappe.master("Subtract"), "Subtract", true); }
    public SubtractPartsOperation(String name) { this(name, name, false); }
    private SubtractPartsOperation(String name, String teil, boolean master) {
        super(name);
        this.master = master;
        ergebnis = new MeshPart(teil);
        ausgabe.teile.add(ergebnis);
        eingaenge.bezeichnung = master ? "subtract_eingaenge" : "eingaenge[" + name + "]";
    }
    public GeometryObjectGroup getInputGeometryObjects() { return eingaenge; }
    /** [V18] Kopie: Abfrage/Auswahl der Eingaenge und das Ziel kommen mit. */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        super.copyProperties(vorlage);
        ziel = ((SubtractPartsOperation) vorlage).ziel;
    }
    public void setTargetPart(MeshPart p) {
        ziel = p;
        Attrappe.merke((master ? "subtract_ziel " : "ziel[" + getPresentationName() + "] ") + p);
    }
    /**
     * Wie Star-CCM+: Flaechen mit gleichem Namen bleiben dieselben Objekte,
     * neue Namen ergeben neue Objekte, verschwundene fallen weg. Wer auf eine
     * verschwundene Flaeche zeigt (Rand, Netz-Regel), zeigt ins Leere.
     */
    @Override public void execute() {
        List<PartSurface> neu = new ArrayList<PartSurface>();
        for (Object o : eingaenge.objekte) {
            GeometryPart p = (GeometryPart) o;
            for (PartSurface f : p.getPartSurfaces()) {
                String name = p.getPresentationName() + "." + f.getPresentationName();
                PartSurface alt = null;
                for (PartSurface e : ergebnis.flaechen) if (e.getPresentationName().equals(name)) alt = e;
                neu.add(alt != null ? alt : new PartSurface(name));
            }
        }
        ergebnis.flaechen.clear();
        ergebnis.flaechen.addAll(neu);
        Attrappe.merke((master ? "subtract_ausfuehren " : "ausfuehren[" + getPresentationName() + "] ") + ergebnis.flaechen);
    }
}
