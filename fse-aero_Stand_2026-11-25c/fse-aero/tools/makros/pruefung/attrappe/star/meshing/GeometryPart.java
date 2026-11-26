package star.meshing;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.common.NamedObject;
public class GeometryPart extends NamedObject {
    protected final List<PartSurface> flaechen = new ArrayList<PartSurface>();
    public GeometryPart(String n, String... flaechenNamen) {
        super(n);
        for (String f : flaechenNamen) flaechen.add(new PartSurface(f));
    }
    public Collection<PartSurface> getPartSurfaces() { return new ArrayList<PartSurface>(flaechen); }
    /** Sammel-Part, in dem dieser Part steckt (null = oberste Ebene). */
    public star.common.CompositePart eltern;
    public void reparent(SimulationPartManager ziel) {
        if (eltern != null) eltern.kinder.remove(this);
        eltern = null;
        ziel.teile.add(this);
        star.common.Attrappe.merke("nach oben " + getPresentationName());
    }
}
