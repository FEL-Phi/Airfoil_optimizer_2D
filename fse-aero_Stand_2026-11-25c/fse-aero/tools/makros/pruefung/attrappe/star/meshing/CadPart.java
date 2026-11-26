package star.meshing;
import java.util.Collection;
import star.common.Attrappe;
public class CadPart extends MeshPart {
    public CadPart(String n, String... f) { super(n, f); }
    public void combinePartSurfaces(Collection<?> welche) {
        Attrappe.merke("vereinen " + getPresentationName() + " (" + welche.size() + ")");
        if (welche.size() != flaechen.size()) throw new IllegalStateException("nicht alle Flaechen uebergeben");
        PartSurface erste = flaechen.get(0);
        flaechen.clear();
        flaechen.add(erste);
    }
}
