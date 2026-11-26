package star.meshing;

import star.common.*;

public class TransformControl extends NamedObject {
    private int index;
    private boolean an = true;
    private final Coordinate ursprung;
    public TransformControl(String n) { this(n, 1, "ursprung"); }
    public TransformControl(String n, int index, String bezeichnung) {
        super(n); this.index = index; ursprung = new Coordinate(bezeichnung, 0, 0, 0);
    }
    public int getIndex() { return index; }
    public void setEnableTransform(boolean b) { an = b; Attrappe.merke((b ? "an " : "aus ") + getPresentationName()); }
    public boolean an() { return an; }
    public Coordinate getOrigin() { return ursprung; }
}
