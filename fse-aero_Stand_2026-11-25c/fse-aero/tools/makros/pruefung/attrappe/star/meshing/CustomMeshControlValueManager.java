package star.meshing;
import java.util.LinkedHashMap;
import java.util.Map;
import star.base.neo.ClientServerObject;
import star.prismmesher.CustomPrismValuesManager;
/**
 * [V19] Die eigenen Werte einer Netz-Regel. Volumen-Regeln haben eine
 * Groesse im Volumen, Flaechen-Regeln Ziel- und Mindestgroesse auf der
 * Oberflaeche - ausser "Windtunnel" (dort ist in der Basis nichts Eigenes
 * eingeschaltet: get liefert null). Die Flaechen-Regeln Airfoil und Boden
 * haben dazu eigene Wandschicht-Werte (CustomPrismValuesManager), wie in
 * 2D_Basis_Frontfluegel_v1.sim.
 */
public class CustomMeshControlValueManager extends star.common.ConditionManager {
    public final Map<Class<?>, PartsRelativeOrAbsoluteSize> groessen = new LinkedHashMap<Class<?>, PartsRelativeOrAbsoluteSize>();
    public CustomPrismValuesManager prism;
    public CustomMeshControlValueManager(CustomMeshControl regel) {
        String n = regel.getPresentationName();
        if (regel instanceof VolumeCustomMeshControl) {
            VolumeControlSize g = new VolumeControlSize(n);
            // Werte der Basis 2D_Basis_Frontfluegel_v1.sim (Stand 15.11.2026)
            g.mm = n.equals("Refinement_1") ? 6.0 : n.equals("Refinement_2") ? 15.0
                 : n.equals("VC_Fluegel") ? 2.5 : n.equals("VC_Nachlauf") ? 5.0 : Double.NaN;
            groessen.put(VolumeControlSize.class, g);
        } else if (n.equals("Boden")) {
            // Boden: eigene Wandschichten, aber keine eigenen Flaechengroessen
            prism = new CustomPrismValuesManager(n);
        } else if (!n.equals("Windtunnel")) {
            PartsTargetSurfaceSize ziel = new PartsTargetSurfaceSize(n);
            PartsMinimumSurfaceSize klein = new PartsMinimumSurfaceSize(n);
            if (n.equals("Airfoil")) {
                ziel.mm = 1.5;
                klein.mm = 0.1;
                prism = new CustomPrismValuesManager(n);
            }
            groessen.put(PartsTargetSurfaceSize.class, ziel);
            groessen.put(PartsMinimumSurfaceSize.class, klein);
        }
        kinder.addAll(groessen.values());
        if (prism != null) kinder.add(prism);
    }
    /** Der Wert "Surface Proximity" ist nur da, solange der Schalter auf Custom steht. */
    public PartsResurfacerSurfaceProximity naehe;
    void naehe(boolean an, String regel) {
        if (naehe != null) kinder.remove(naehe);
        naehe = an ? new PartsResurfacerSurfaceProximity(regel) : null;
        if (naehe != null) kinder.add(naehe);
    }
    public void wie(CustomMeshControlValueManager vorlage) {
        if (vorlage.naehe != null) {
            naehe(true, vorlage.naehe.regel);
            naehe.punkte = vorlage.naehe.punkte;
            naehe.setSearchDirection(vorlage.naehe.getSearchDirection());
        }
        for (Map.Entry<Class<?>, PartsRelativeOrAbsoluteSize> e : vorlage.groessen.entrySet())
            if (groessen.containsKey(e.getKey())) groessen.get(e.getKey()).mm = e.getValue().mm;
        if (prism != null && vorlage.prism != null) prism.wie(vorlage.prism);
    }
}
