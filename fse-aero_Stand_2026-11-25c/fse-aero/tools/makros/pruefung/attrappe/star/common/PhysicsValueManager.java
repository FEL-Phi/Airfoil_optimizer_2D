package star.common;
import java.util.HashMap;
import java.util.Map;
public class PhysicsValueManager {
    public final Map<Class<?>, Object> werte = new HashMap<Class<?>, Object>();
    public <T> T get(Class<T> art) {
        Object w = werte.get(art);
        if (w == null) throw new IllegalArgumentException("kein Wert " + art.getSimpleName());
        return art.cast(w);
    }
}
