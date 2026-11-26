package star.base.query;
import java.util.ArrayList;
import java.util.List;
public class CompoundPredicate extends QueryPredicate {
    private final CompoundOperator art;
    private final List<QueryPredicate> teile = new ArrayList<QueryPredicate>();
    public CompoundPredicate(CompoundOperator art, List<? extends QueryPredicate> teile) {
        this.art = art; this.teile.addAll(teile);
    }
    @Override public boolean passt(String name) {
        for (QueryPredicate p : teile) {
            if (art == CompoundOperator.And && !p.passt(name)) return false;
            if (art == CompoundOperator.Or && p.passt(name)) return true;
        }
        return art == CompoundOperator.And;
    }
    @Override public String toString() {
        StringBuilder s = new StringBuilder("(");
        for (QueryPredicate p : teile) s.append(s.length() > 1 ? (art == CompoundOperator.And ? " & " : " | ") : "").append(p);
        return s.append(")").toString();
    }
}
