package star.common;
/** [V24] Tabellen - nur XyzInternalTable fuer die Wandwerte. */
public class TableManager {
    @SuppressWarnings("unchecked")
    public <T extends Table> T createTable(Class<T> art) {
        if (Attrappe.szenario().equals("ohne_tabellen")) throw new IllegalStateException("keine Tabellen in dieser Attrappe");
        Attrappe.merke("tabelle_anlegen " + art.getSimpleName());
        return (T) new XyzInternalTable();
    }
    public void removeObjects(Table... weg) {
        for (Table t : weg) Attrappe.merke("tabelle_entfernen " + t.getPresentationName());
    }
}
