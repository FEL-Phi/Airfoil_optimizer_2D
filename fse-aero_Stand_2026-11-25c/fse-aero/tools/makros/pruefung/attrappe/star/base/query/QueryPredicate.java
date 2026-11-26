package star.base.query;
/** Bedingung einer Namensabfrage. Die Attrappe kennt nur Namen. */
public abstract class QueryPredicate {
    public abstract boolean passt(String name);
}
