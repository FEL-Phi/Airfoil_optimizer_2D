package star.base.query;
import java.util.Collections;
import java.util.Set;
/** Namensabfrage ("Trichter" im Auswahlfenster). */
public class Query {
    public enum Modifier { STANDARD }
    public static final Set<Modifier> STANDARD_MODIFIERS = Collections.singleton(Modifier.STANDARD);
    private final QueryPredicate bedingung;
    public Query(QueryPredicate bedingung, Set<Modifier> art) {
        if (bedingung == null || art == null) throw new IllegalArgumentException("Abfrage ohne Bedingung");
        this.bedingung = bedingung;
    }
    private boolean attrappe;
    private Query() { bedingung = null; attrappe = true; }
    /** [V21] Nur fuer die Attrappe: eine Abfrage, wie sie eine Darstellung der Basis haben kann. */
    public static Query attrappe() { return new Query(); }
    public QueryPredicate getPredicate() { return bedingung; }
    public boolean passt(String name) { return bedingung.passt(name); }
    @Override public String toString() { return attrappe ? "Attrappe-Abfrage" : bedingung.toString(); }
}
