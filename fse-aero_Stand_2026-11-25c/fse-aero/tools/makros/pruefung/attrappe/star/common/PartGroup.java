package star.common;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
public class PartGroup {
    public final List<Object> objekte = new ArrayList<Object>();
    public void setObjects(Object... neu) { objekte.clear(); objekte.addAll(Arrays.asList(neu)); }
    public void setObjects(Collection<?> neu) {
        objekte.clear(); objekte.addAll(neu);
        StringBuilder s = new StringBuilder();
        for (Object o : neu) s.append(o instanceof NamedObject ? ((NamedObject) o).getPresentationName() : "?").append(' ');
        Attrappe.merke("Parts setzen: " + s.toString().trim());
    }
    private Object abfrage;
    public void setQuery(Object abfrage) {
        this.abfrage = abfrage;
        if (abfrage != null && abfrage.toString().startsWith("Attrappe-Abfrage")) Attrappe.merke("Abfrage zurueck");
    }
    public boolean hasQuery() { return abfrage != null; }
    public star.base.query.Query getQuery() { return (star.base.query.Query) abfrage; }
    /** [V21] Nur fuer die Attrappe: Auswahl setzen ohne Protokoll. */
    public void attrappeSetzen(Object... neu) { objekte.clear(); objekte.addAll(Arrays.asList(neu)); }
    /** [V21] Nur fuer die Attrappe: so tun, als waehle eine Abfrage die Teile aus. */
    public void attrappeAbfrage() { abfrage = star.base.query.Query.attrappe(); }
    public Collection<NamedObject> getObjects() {
        List<NamedObject> l = new ArrayList<NamedObject>();
        for (Object o : objekte) l.add((NamedObject) o);
        return l;
    }
}
