package star.meshing;
/** [V19] Schalter "Surface Proximity" einer Flaechen-Regel: Parent / Custom / Disable. */
public class PartsSurfaceProximityOption extends star.base.neo.ClientServerObject {
    public enum Type { DEFAULT, CUSTOM_VALUES, DISABLE }
    private Type wahl = Type.DEFAULT;
    private final CustomMeshControl regel;
    PartsSurfaceProximityOption(CustomMeshControl regel) { this.regel = regel; }
    public Type gewaehlt() { return wahl; }
    public void setSelected(Type t) {
        wahl = t;
        star.common.Attrappe.merke("naehe_schalter[" + regel.getPresentationName() + "] " + t);
        regel.getCustomValues().naehe(t == Type.CUSTOM_VALUES, regel.getPresentationName());
    }
}
