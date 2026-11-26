package star.base.query;
public class NamePredicate extends QueryPredicate {
    private final NameOperator art;
    private final String text;
    public NamePredicate(NameOperator art, String text) { this.art = art; this.text = text; }
    @Override public boolean passt(String name) {
        return art == NameOperator.Contains ? name.contains(text) : !name.contains(text);
    }
    @Override public String toString() { return (art == NameOperator.Contains ? "+" : "-") + text; }
}
