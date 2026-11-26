package star.common;
import java.util.LinkedHashMap;
import java.util.Map;
public class BoundaryManager {
    public final Map<String, Boundary> raender = new LinkedHashMap<String, Boundary>();
    public java.util.Collection<Boundary> getBoundaries() { return new java.util.ArrayList<Boundary>(raender.values()); }
    public Boundary getBoundary(String name) {
        Boundary b = raender.get(name);
        if (b == null) throw new IllegalArgumentException("Rand fehlt: " + name);
        return b;
    }
}
