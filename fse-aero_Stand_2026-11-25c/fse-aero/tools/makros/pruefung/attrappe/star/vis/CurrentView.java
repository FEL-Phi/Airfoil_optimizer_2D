package star.vis;
import star.base.neo.DoubleVector;
import star.common.Attrappe;
/** Kamera einer Szene - merkt sich, was gesetzt wird. */
public class CurrentView {
    private final String szene;
    public CurrentView(String szene) { this.szene = szene; }
    public void setFocalPoint(DoubleVector v) { Attrappe.merke("kamera " + szene + " ziel " + v); }
    public void setPosition(DoubleVector v) { Attrappe.merke("kamera " + szene + " position " + v); }
    public void setViewUp(DoubleVector v) { Attrappe.merke("kamera " + szene + " oben " + v); }
    public void setProjectionModeToParallel() { Attrappe.merke("kamera " + szene + " parallel"); }
    public void setParallelScale(double s) { Attrappe.merke(String.format(java.util.Locale.ROOT, "kamera %s massstab %.4f", szene, s)); }
}
