package star.common;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.base.neo.ClientServerObject;
import star.base.neo.ClientServerObjectManager;
/** [V19] Ordner mit Einstellungen (eigene Werte einer Netz-Regel, Wandschicht-Werte, ...). */
public abstract class ConditionManager extends ClientServerObjectManager<ClientServerObject> {
    protected final List<ClientServerObject> kinder = new ArrayList<ClientServerObject>();
    @Override public Collection<ClientServerObject> getObjects() { return new ArrayList<ClientServerObject>(kinder); }
    /** Wie in Star-CCM+: nur was eingeschaltet ist, ist da - sonst null. */
    public <T extends ClientServerObject> T get(Class<T> art) {
        for (ClientServerObject k : kinder) if (k.getClass() == art) return art.cast(k);
        return null;
    }
}
