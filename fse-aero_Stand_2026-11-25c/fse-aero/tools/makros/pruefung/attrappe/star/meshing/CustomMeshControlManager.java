package star.meshing;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
public class CustomMeshControlManager {
    public final List<CustomMeshControl> regeln = new ArrayList<CustomMeshControl>();
    public Collection<CustomMeshControl> getObjects() { return new ArrayList<CustomMeshControl>(regeln); }
}
