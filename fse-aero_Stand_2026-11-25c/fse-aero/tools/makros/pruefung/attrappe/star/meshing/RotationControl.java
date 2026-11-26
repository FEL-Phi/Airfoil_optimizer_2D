package star.meshing;

import star.common.*;

/** Drehung - wie "Rotate" in Transform_AOA_1 der Basis vom 12.11.2026. */
public class RotationControl extends TransformControl {
    private final Coordinate achse;
    private final ScalarPhysicalQuantity winkel;
    public RotationControl(String n, int index, String op, double grad) {
        super(n, index, "drehpunkt[" + op + "]");
        achse = new Coordinate("achse[" + op + "]", 1, 0, 0);
        winkel = new ScalarPhysicalQuantity(grad, "winkel[" + op + "]");
    }
    public Coordinate getAxisVector() { return achse; }
    public ScalarPhysicalQuantity getAngle() { return winkel; }
}
