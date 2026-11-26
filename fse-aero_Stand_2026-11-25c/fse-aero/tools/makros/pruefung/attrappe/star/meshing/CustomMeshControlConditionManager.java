package star.meshing;
/** [V19] Die Schalter einer Netz-Regel ("Controls"). Flaechen-Regeln haben den Schalter fuer Surface Proximity. */
public class CustomMeshControlConditionManager extends star.common.ConditionManager {
    public CustomMeshControlConditionManager(CustomMeshControl regel) {
        if (regel instanceof SurfaceCustomMeshControl) kinder.add(new PartsSurfaceProximityOption(regel));
    }
}
