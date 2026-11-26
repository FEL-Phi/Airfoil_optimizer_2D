package star.vis;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
/** [V21] Die Darstellungen einer Szene. */
public class DisplayerManager {
    public final List<DisplayerBase> alle = new ArrayList<DisplayerBase>();
    public Collection<DisplayerBase> getObjects() { return new ArrayList<DisplayerBase>(alle); }
}
