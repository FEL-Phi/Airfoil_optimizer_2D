package star.vis;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.common.Attrappe;
import star.common.NamedObject;
import star.common.Region;
import star.common.RegionManager;
public class SceneManager {
    /** [V21] Die Szenen bleiben dieselben (wie in Star), mit Darstellungen auf der Vorlage. */
    private List<Scene> szenen;
    public Collection<Scene> getScenes() {
        if (szenen == null) {
            szenen = new ArrayList<Scene>();
            Region vorlage = RegionManager.einzig == null ? null : RegionManager.einzig.haupt();
            Scene netz = new Scene("Mesh Scene 1");
            Scene skalar = new Scene("Velocity_Master");
            if (vorlage != null) {
                Displayer d = new Displayer("Mesh 1");
                d.getInputParts().attrappeSetzen(vorlage);
                netz.getDisplayerManager().alle.add(d);
                Displayer s = new Displayer("Scalar 1");
                // Region und Rand Airfoil der Vorlage, ueber eine Abfrage ausgewaehlt
                s.getInputParts().attrappeSetzen(vorlage, vorlage.getBoundaryManager().getBoundary("Airfoil"));
                s.getInputParts().attrappeAbfrage();
                skalar.getDisplayerManager().alle.add(s);
            }
            szenen.add(netz);
            szenen.add(skalar);
            if (Attrappe.szenario().equals("geometrie_szene")) {
                Scene geo = new Scene("Geometrie_Master");
                Displayer g = new Displayer("Geometrie 1");
                g.getInputParts().attrappeSetzen(new NamedObject("Airfoil_Master"));
                geo.getDisplayerManager().alle.add(g);
                szenen.add(geo);
            }
        }
        return new ArrayList<Scene>(szenen);
    }
}
