package star.surfacetools;
import star.common.ScalarPhysicalQuantity;
import star.meshing.MeshOperation;
import star.meshing.MeshPart;
/** [V18] Offset um das Profil - sein Ausgabe-Teil geht in die Netz-Regel Refinement_1. */
public class OffsetPartsOperation extends MeshOperation {
    private ScalarPhysicalQuantity abstand;
    public OffsetPartsOperation(String name) { this(name, name); }
    public OffsetPartsOperation(String name, String teil) {
        super(name);
        ausgabe.teile.add(new MeshPart(teil, "Offset"));
        abstand = new ScalarPhysicalQuantity(0.01, "offset_abstand[" + name + "]");
    }
    /** [V19] Abstand der Huelle vom Profil, in Metern. */
    public ScalarPhysicalQuantity getDistance() { return abstand; }
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        super.copyProperties(vorlage);
        abstand = new ScalarPhysicalQuantity(((OffsetPartsOperation) vorlage).abstand.getSIValue(),
                "offset_abstand[" + getPresentationName() + "]");
    }
}
