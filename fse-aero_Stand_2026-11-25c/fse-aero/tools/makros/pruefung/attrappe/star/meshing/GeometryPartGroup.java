package star.meshing;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.base.query.Query;
import star.common.NamedObject;

public class GeometryPartGroup {
    public final List<GeometryPart> teile = new ArrayList<GeometryPart>();
    public Query anfrage;
    public Collection<GeometryPart> getObjects() { return new ArrayList<GeometryPart>(teile); }
    public void setQuery(Query anfrage) { this.anfrage = anfrage; }
    public Query getQuery() { return anfrage; }
    public void setObjects(Collection<? extends GeometryPart> neu) {
        teile.clear();
        teile.addAll(neu);
        star.common.Attrappe.merke("region_teile " + teile);
    }
    public void aufloesen(Collection<? extends GeometryPart> kandidaten) {
        if (anfrage == null) return;
        teile.clear();
        for (GeometryPart k : kandidaten) if (anfrage.passt(k.getPresentationName())) teile.add(k);
    }
    @Override public String toString() {
        return (anfrage != null ? "Abfrage " + anfrage + " " : "fest ") + teile;
    }
}
