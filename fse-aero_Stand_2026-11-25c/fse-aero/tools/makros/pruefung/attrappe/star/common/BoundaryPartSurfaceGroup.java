package star.common;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.base.query.Query;
import star.meshing.PartSurface;
public class BoundaryPartSurfaceGroup {
    public final List<PartSurface> objekte = new ArrayList<PartSurface>();
    /** Namensabfrage. Die Attrappe wertet sie nie selbst aus (siehe GeometryObjectGroup.aufloesen). */
    public Query anfrage;
    public Collection<PartSurface> getObjects() { return new ArrayList<PartSurface>(objekte); }
    public void setQuery(Query anfrage) { this.anfrage = anfrage; }
    public Query getQuery() { return anfrage; }
    public void setObjects(Collection<? extends PartSurface> neu) {
        objekte.clear();
        objekte.addAll(neu);
        Attrappe.merke("rand_flaechen " + objekte);
    }
    @Override public String toString() {
        return (anfrage != null ? "Abfrage " + anfrage + " " : "fest ") + objekte;
    }
}
