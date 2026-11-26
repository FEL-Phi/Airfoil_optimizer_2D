package star.meshing;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.base.query.Query;
import star.common.Attrappe;
import star.common.NamedObject;
public class GeometryObjectGroup {
    public final List<Object> objekte = new ArrayList<Object>();
    public String bezeichnung;
    /** Namensabfrage - oder null bei fester Auswahl. */
    public Query anfrage;
    public GeometryObjectGroup() { this("gruppe"); }
    public GeometryObjectGroup(String bezeichnung) { this.bezeichnung = bezeichnung; }
    public void setQuery(Query anfrage) { this.anfrage = anfrage; }
    public Query getQuery() { return anfrage; }
    public Collection<Object> getObjects() { return new ArrayList<Object>(objekte); }
    // wie im echten Star-CCM+ 2606: setObjects(Collection<? extends GeometryObject>)
    public void setObjects(java.util.Collection<?> neu) {
        objekte.clear();
        for (Object o : neu) objekte.add(o);
        Attrappe.merke(bezeichnung + " " + objekte);
    }
    /**
     * Die Abfrage auswerten - gegen das, was es beim START des Vernetzens
     * gibt. Was erst waehrend des Vernetzens entsteht, sieht sie nicht
     * (so verhaelt sich Star-CCM+ im Batch-Lauf, beobachtet 14./15.11.2026).
     */
    public void aufloesen(Collection<? extends NamedObject> kandidaten) {
        if (anfrage == null) return;
        objekte.clear();
        for (NamedObject k : kandidaten) if (anfrage.passt(k.getPresentationName())) objekte.add(k);
    }
    /** Alles uebernehmen wie bei copyProperties. */
    public void wie(GeometryObjectGroup vorlage) {
        anfrage = vorlage.anfrage;
        objekte.clear();
        objekte.addAll(vorlage.objekte);
    }
    @Override public String toString() {
        return (anfrage != null ? "Abfrage " + anfrage + " " : "fest ") + objekte;
    }
}
