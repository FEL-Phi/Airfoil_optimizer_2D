package star.meshing;

import star.common.*;

public class MeshOperation extends NamedObject {
    private final GeometryObjectGroup eingabe;
    public final GeometryPartGroup ausgabe = new GeometryPartGroup();
    public MeshOperation(String n) { super(n); eingabe = new GeometryObjectGroup("eingabe_" + n); }
    public GeometryObjectGroup getInputGeometryObjects() { return eingabe; }
    public GeometryPartGroup getOutputParts() { return ausgabe; }
    public void execute() {}
    /** [V18] Wie Copy/Paste im Baum: Eingaenge (Abfrage oder feste Auswahl) uebernehmen. */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        if (vorlage.getClass() != getClass())
            throw new IllegalArgumentException("copyProperties: " + getClass().getSimpleName()
                    + " von " + vorlage.getClass().getSimpleName());
        getInputGeometryObjects().wie(((MeshOperation) vorlage).getInputGeometryObjects());
        Attrappe.merke("eigenschaften " + getPresentationName() + " <- " + vorlage);
    }
}
