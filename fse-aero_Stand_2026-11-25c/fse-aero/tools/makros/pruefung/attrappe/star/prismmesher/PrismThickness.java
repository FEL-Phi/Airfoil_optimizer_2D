package star.prismmesher;
public class PrismThickness extends star.meshing.PartsRelativeOrAbsoluteSize {
    public PrismThickness(String regel, double mm) { super("prism_dicke[" + regel + "]"); this.mm = mm; }
}
