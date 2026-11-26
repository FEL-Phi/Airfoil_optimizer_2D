package star.common;
public class Boundary extends NamedObject {
    private final BoundaryPartSurfaceGroup flaechen = new BoundaryPartSurfaceGroup();
    private final PhysicsValueManager werte = new PhysicsValueManager();
    private final Region region;
    public Boundary(String n, Region region) { super(n); this.region = region; }
    public BoundaryPartSurfaceGroup getPartSurfaceGroup() { return flaechen; }
    public PhysicsValueManager getValues() { return werte; }
    public Region getRegion() { return region; }
}
