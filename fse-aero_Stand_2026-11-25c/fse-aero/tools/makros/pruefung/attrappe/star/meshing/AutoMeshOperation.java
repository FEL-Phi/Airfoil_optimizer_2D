package star.meshing;
public class AutoMeshOperation extends MeshOperation {
    private final CustomMeshControlManager regeln = new CustomMeshControlManager();
    public AutoMeshOperation(String n) { super(n); }
    public CustomMeshControlManager getCustomMeshControls() { return regeln; }
    /** [V18] Beim Kopieren kommen alle Netz-Regeln mit - samt Abfrage oder fester Auswahl. */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        super.copyProperties(vorlage);
        regeln.regeln.clear();
        for (CustomMeshControl r : ((AutoMeshOperation) vorlage).getCustomMeshControls().regeln) {
            CustomMeshControl neu = r instanceof VolumeCustomMeshControl
                    ? new VolumeCustomMeshControl(r.getPresentationName())
                    : new SurfaceCustomMeshControl(r.getPresentationName());
            neu.getGeometryObjects().wie(r.getGeometryObjects());
            neu.wie(r);
            neu.getGeometryObjects().bezeichnung = "regel " + r.getPresentationName() + "[" + getPresentationName() + "]";
            regeln.regeln.add(neu);
        }
    }
}
