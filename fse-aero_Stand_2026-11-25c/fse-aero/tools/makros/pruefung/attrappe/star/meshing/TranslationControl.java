package star.meshing;

import star.common.*;

public class TranslationControl extends TransformControl {
    private final Coordinate vektor;
    public TranslationControl(String n, double x, double y, double z) { this(n, 1, "translate", x, y, z); }
    public TranslationControl(String n, int index, String bezeichnung, double x, double y, double z) {
        super(n, index, "ursprung " + n);
        vektor = new Coordinate(bezeichnung, x, y, z);
    }
    public Coordinate getTranslationVector() { return vektor; }
}
