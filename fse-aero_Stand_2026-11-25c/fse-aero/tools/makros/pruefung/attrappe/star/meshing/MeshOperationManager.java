package star.meshing;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import star.common.Attrappe;
public class MeshOperationManager {
    public MeshOperationManager(SimulationPartManager t) {}
    public Collection<MeshOperation> getObjects() {
        List<MeshOperation> ops = new ArrayList<MeshOperation>();
        if (SimulationPartManager.transform != null) ops.add(SimulationPartManager.transform);
        if (SimulationPartManager.offset != null) ops.add(SimulationPartManager.offset);
        ops.add(SimulationPartManager.subtract);
        if (SimulationPartManager.badge != null) ops.add(SimulationPartManager.badge);
        ops.add(SimulationPartManager.netz);
        if (SimulationPartManager.netzAoa != null) ops.add(SimulationPartManager.netzAoa);
        if (!SimulationPartManager.KOPIEN.isEmpty()) {
            ops.addAll(SimulationPartManager.KOPIEN);
        } else {
            ops.addAll(SimulationPartManager.KETTE_TRANSFORM);
            ops.addAll(SimulationPartManager.KETTE_SUBTRACT);
            ops.addAll(SimulationPartManager.KETTE_NETZ);
        }
        return ops;
    }
    public MeshOperation getObject(String name) {
        for (MeshOperation op : getObjects()) if (op.getPresentationName().equals(name)) return op;
        throw new IllegalArgumentException("keine Operation " + name);
    }
    /**
     * [V18] Wie in der Aufnahme vom 15.11.2026: eine LEERE Operation der
     * genannten Art mit dem genannten Namen. Die Einstellungen kommen erst
     * mit copyProperties.
     */
    public MeshOperation createCopyOfMeshOperation(String klasse, String name) {
        for (MeshOperation op : getObjects())
            if (op.getPresentationName().equals(name)) throw new IllegalArgumentException("Name vergeben: " + name);
        String art = klasse.substring(klasse.lastIndexOf('.') + 1);
        MeshOperation neu;
        if (art.equals("TransformPartsOperation")) {
            neu = new TransformPartsOperation(name);
            SimulationPartManager.KETTE_TRANSFORM.add((TransformPartsOperation) neu);
        } else if (art.equals("OffsetPartsOperation")) {
            neu = new star.surfacetools.OffsetPartsOperation(name);
            SimulationPartManager.alleTeile().addAll(neu.getOutputParts().teile);
        } else if (art.equals("SubtractPartsOperation")) {
            neu = new SubtractPartsOperation(name);
            SimulationPartManager.alleTeile().add(((SubtractPartsOperation) neu).ergebnis);
            SimulationPartManager.KETTE_SUBTRACT.add((SubtractPartsOperation) neu);
        } else if (art.equals("PrepareFor2dOperation")) {
            neu = new PrepareFor2dOperation(name);
        } else if (art.equals("AutoMeshOperation2d")) {
            neu = new AutoMeshOperation2d(name);
            SimulationPartManager.KETTE_NETZ.add((AutoMeshOperation2d) neu);
        } else {
            throw new IllegalArgumentException("die Attrappe kann " + klasse + " nicht anlegen");
        }
        SimulationPartManager.KOPIEN.add(neu);
        Attrappe.merke("operation_kopieren " + art + " " + name);
        return neu;
    }
    private final Ordner ordner = new Ordner();
    public Ordner getGroupsManager() { return ordner; }
    /** Gruppenordner im Baum (nur Ordnung). */
    public static class Ordner {
        public final java.util.Map<String, List<String>> inhalt = new java.util.LinkedHashMap<String, List<String>>();
        public void createGroup(String name) { inhalt.put(name, new ArrayList<String>()); }
        /** Wie Star-CCM+ 2606: legt den Ordner an - gibt es den Namen schon, heisst der neue "<Name> 2". */
        public void groupObjects(String name, Collection<? extends star.base.neo.ClientServerObject> was) {
            if (inhalt.containsKey(name)) name = name + " 2";
            inhalt.put(name, new ArrayList<String>());
            for (Object o : was) inhalt.get(name).add(String.valueOf(o));
            Attrappe.merke("ordner " + name + " " + inhalt.get(name));
        }
    }
}
