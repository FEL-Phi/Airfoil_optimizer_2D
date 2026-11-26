package star.meshing;
import star.common.Coordinate;
/** [V19] Ein Quader als Teil (Zone_Fluegel, Zone_Nachlauf) - zwei Ecken, in Metern. */
public class SimpleBlockPart extends MeshPart {
    private final Coordinate ecke1, ecke2;
    public SimpleBlockPart(String name, double[] a, double[] b) {
        super(name, "Body 1");
        ecke1 = new Coordinate("ecke1[" + name + "]", a[0], a[1], a[2]);
        ecke2 = new Coordinate("ecke2[" + name + "]", b[0], b[1], b[2]);
    }
    public Coordinate getCorner1() { return ecke1; }
    public Coordinate getCorner2() { return ecke2; }
}
