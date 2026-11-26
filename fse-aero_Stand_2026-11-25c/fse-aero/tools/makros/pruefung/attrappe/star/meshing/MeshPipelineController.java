package star.meshing;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import star.common.Attrappe;
import star.common.RegionManager;
public class MeshPipelineController {
    private final RegionManager regionen;
    public MeshPipelineController(RegionManager r) { regionen = r; }
    /**
     * Die Kette der Basis-Sim: Transform (verschiebt alles, was die
     * Namensabfrage "enthaelt Airfoil_Master" erfasst), Subtract, Netz.
     * Merkt sich, wo der tiefste Punkt des Profils danach liegt.
     */
    /** [V25] Szenario "vertex": wie DD-Lauf v4 INITIAL_0007 - beim Offset-Abstand der Basis scheitert das Netz. */
    public static double vertexAbstand = Double.NaN;

    public void generateVolumeMesh() {
        Attrappe.merke("vernetzen");
        String sz = Attrappe.szenario();
        if (sz.equals("vertex") || sz.equals("vertex_immer")) {
            double a = SimulationPartManager.offset != null
                    ? SimulationPartManager.offset.getDistance().getSIValue() : Double.NaN;
            if (Double.isNaN(vertexAbstand)) vertexAbstand = a;
            boolean unveraendert = Double.isNaN(a) || Math.abs(a - vertexAbstand) < 1e-12;
            if (sz.equals("vertex_immer") || unveraendert)
                throw new star.base.neo.NeoException("Auto source mesher does not support "
                        + "vertex-connected source surfaces and prism meshing. Command: GenerateVolumeMesh");
        }
        boolean profilDa = false;
        for (GeometryPart p : alle())
            if (p.getPresentationName().contains("Airfoil_Master")) profilDa = true;
        boolean erfasst = profilDa && !Attrappe.szenario().equals("abfrage_falsch");
        double y = (erfasst && SimulationPartManager.transform != null)
                ? SimulationPartManager.transform.verschiebung()[1] : 0.0;
        Attrappe.tiefsterPunktM = y - Attrappe.durchhangM();
        SubtractPartsOperation s = SimulationPartManager.subtract;
        s.execute();
        if (!s.ziel.getPresentationName().equals("Farfield")) throw new IllegalStateException("Ziel ist nicht Farfield");
        if (s.eingaenge.objekte.size() < 2) throw new IllegalStateException("Subtract ohne Profil");
        Set<String> namen = new HashSet<String>();
        for (GeometryPart p : alle())
            if (!namen.add(p.getPresentationName())) throw new IllegalStateException("Name doppelt: " + p);
        if (Attrappe.szenario().equals("rand_fehlt")) regionen.haupt().getBoundaryManager().raender.remove("Ground");
        ketten(y);
    }

    /**
     * Winkel-Ketten: Transform_AOA_k kopiert, was "Airfoil_Master" oder
     * "Refinement" heisst (schon von "Transform" verschoben), dreht und
     * schiebt die Kopien. Der tiefste Punkt der Kopie: Nasenhoehe danach
     * minus Durchhang dieses Winkels (liefert der Test). Gedreht werden muss
     * um die Nase - sonst landet die Kopie woanders (Drehpunkt-Fehler wird
     * als 1 m Hoehenfehler sichtbar).
     */
    private void ketten(double yMaster) {
        // [V18] Was es beim Start des Vernetzens gibt. Abfragen sehen nur das -
        // nicht, was erst in diesem Durchgang entsteht (wie Star-CCM+ im Batch).
        List<GeometryPart> start = new ArrayList<GeometryPart>(alle());
        for (MeshOperation op : SimulationPartManager.KOPIEN) {
            op.getInputGeometryObjects().aufloesen(start);
            if (op instanceof AutoMeshOperation)
                for (CustomMeshControl r : ((AutoMeshOperation) op).getCustomMeshControls().regeln)
                    if (r instanceof VolumeCustomMeshControl) r.getGeometryObjects().aufloesen(start);
        }
        for (CustomMeshControl r : SimulationPartManager.netz.getCustomMeshControls().regeln)
            if (r instanceof VolumeCustomMeshControl) r.getGeometryObjects().aufloesen(start);
        for (star.common.Region r : regionen.getRegions()) r.getPartGroup().aufloesen(start);
        for (int i = 0; i < SimulationPartManager.KETTE_TRANSFORM.size(); i++) {
            int k = i + 1;
            TransformPartsOperation tr = SimulationPartManager.KETTE_TRANSFORM.get(i);
            // "_AOA_1" (alte Basis, Ketten liegen fertig drin) oder "_AOA_01" (kopiert)
            String zusatz = tr.getPresentationName().substring(tr.getPresentationName().indexOf("_AOA_"));
            boolean kopiert = SimulationPartManager.KOPIEN.contains(tr);
            List<GeometryPart> neu = new ArrayList<GeometryPart>();
            for (GeometryPart p : start) {
                String n = p.getPresentationName();
                boolean nimmt = kopiert ? tr.getInputGeometryObjects().objekte.contains(p)
                        : (n.startsWith("Airfoil_Master") || n.startsWith("Refinement")) && !n.contains("_Transform_AOA_");
                if (nimmt) {
                    String kopie = n + "_Transform" + zusatz;
                    GeometryPart alt = null;
                    for (GeometryPart q : tr.getOutputParts().teile) if (q.getPresentationName().equals(kopie)) alt = q;
                    if (alt == null) {
                        List<String> f = new ArrayList<String>();
                        for (PartSurface s : p.getPartSurfaces()) f.add(s.getPresentationName());
                        alt = new MeshPart(kopie, f.toArray(new String[0]));
                    }
                    neu.add(alt);
                }
            }
            if (tr.getCreateNewOutputParts()) {
                for (GeometryPart q : tr.getOutputParts().teile) SimulationPartManager.alleTeile().remove(q);
                tr.getOutputParts().teile.clear();
                tr.getOutputParts().teile.addAll(neu);
                SimulationPartManager.alleTeile().addAll(neu);
            }
            SubtractPartsOperation sub = SimulationPartManager.KETTE_SUBTRACT.get(i);
            sub.execute();
            RotationControl d = tr.drehung();
            double fehlerDrehpunkt = 0.0;
            if (d != null) {
                double[] o = d.getOrigin().werte();
                fehlerDrehpunkt = Math.abs(o[0] - 5.0) + Math.abs(o[1] - yMaster);
            }
            double y = yMaster + tr.verschiebung()[1] + fehlerDrehpunkt;
            boolean profilDrin = false;
            for (Object o : sub.eingaenge.objekte)
                if (((GeometryPart) o).getPresentationName().startsWith("Airfoil_Master")) profilDrin = true;
            Attrappe.TIEFSTER_JE_REGION.put("Fluid" + zusatz,
                    profilDrin ? y - Attrappe.durchhangKetteM(k) : Double.NaN);
        }
    }
    private java.util.List<GeometryPart> alle() { return SimulationPartManager.alleTeile(); }
}
