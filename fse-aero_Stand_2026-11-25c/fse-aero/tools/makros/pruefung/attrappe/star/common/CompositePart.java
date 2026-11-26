package star.common;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.meshing.GeometryPart;
/** Sammel-Part, wie ihn Star-CCM+ fuer eine STEP mit mehreren Koerpern anlegt. */
public class CompositePart extends GeometryPart {
    public final List<GeometryPart> kinder = new ArrayList<GeometryPart>();
    public CompositePart(String n) { super(n); }
    public Collection<GeometryPart> getLeafParts() { return new ArrayList<GeometryPart>(kinder); }
}
