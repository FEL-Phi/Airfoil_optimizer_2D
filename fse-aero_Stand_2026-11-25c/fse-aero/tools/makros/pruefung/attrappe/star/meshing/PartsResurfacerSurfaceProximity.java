package star.meshing;
/** [V19] Die Fassung fuer Netz-Regeln: mit Suchrichtung (ins Teil, nach aussen, beides). */
public class PartsResurfacerSurfaceProximity extends SurfaceProximity {
    public enum SearchDirection { INSIDE, OUTSIDE, BOTH }
    private SearchDirection richtung = SearchDirection.OUTSIDE;
    public PartsResurfacerSurfaceProximity(String regel) { super(regel); }
    public SearchDirection getSearchDirection() { return richtung; }
    public void setSearchDirection(SearchDirection r) {
        richtung = r; star.common.Attrappe.merke("naehe_richtung[" + regel + "] " + r);
    }
}
