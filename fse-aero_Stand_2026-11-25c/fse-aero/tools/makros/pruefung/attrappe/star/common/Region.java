package star.common;
public class Region extends NamedObject {
    private final BoundaryManager raender = new BoundaryManager();
    private final star.meshing.GeometryPartGroup teile = new star.meshing.GeometryPartGroup();
    public Region(String n) { super(n); }
    public BoundaryManager getBoundaryManager() { return raender; }
    /** [V18] Die Teile, die zu dieser Region gehoeren. */
    public star.meshing.GeometryPartGroup getPartGroup() { return teile; }
}
