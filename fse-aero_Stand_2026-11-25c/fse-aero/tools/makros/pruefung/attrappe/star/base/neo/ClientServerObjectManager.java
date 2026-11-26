package star.base.neo;
import java.util.Collection;
/** [V19] Ein Ordner im Baum, der Objekte verwaltet - getObjects() liefert seine Kinder. */
public abstract class ClientServerObjectManager<T extends ClientServerObject> extends ClientServerObject {
    public abstract Collection<T> getObjects();
}
