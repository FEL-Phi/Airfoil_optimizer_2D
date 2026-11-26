package star.meshing;
import star.common.NamedObject;
public class CustomMeshControl extends NamedObject {
    private final GeometryObjectGroup ziele;
    private boolean an = true;
    private final CustomMeshControlValueManager werte;
    private CustomMeshControlConditionManager schalter;
    public CustomMeshControl(String n) {
        super(n);
        ziele = new GeometryObjectGroup("regel " + n);
        werte = new CustomMeshControlValueManager(this);
    }
    public GeometryObjectGroup getGeometryObjects() { return ziele; }
    /** [V19] "Enable Control" im Eigenschaftenfenster der Regel. */
    public boolean getEnableControl() { return an; }
    public void setEnableControl(boolean b) { an = b; star.common.Attrappe.merke("regel_" + (b ? "an " : "aus ") + getPresentationName()); }
    /** [V19] Die eigenen Werte der Regel (Groessen). */
    public CustomMeshControlValueManager getCustomValues() { return werte; }
    /** [V19] Die Schalter der Regel. */
    public CustomMeshControlConditionManager getCustomConditions() {
        if (schalter == null) schalter = new CustomMeshControlConditionManager(this);
        return schalter;
    }
    /** Alles von der Vorlage uebernehmen (copyProperties der Vernetzung). */
    public void wie(CustomMeshControl vorlage) {
        an = vorlage.an;
        werte.wie(vorlage.werte);
    }
}
