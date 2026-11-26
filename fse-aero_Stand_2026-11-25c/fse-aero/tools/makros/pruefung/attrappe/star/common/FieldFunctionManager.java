package star.common;
import star.flow.PressureCoefficientFunction;
public class FieldFunctionManager {
    public UserFieldFunction createFieldFunction() { Attrappe.merke("feldfunktion_anlegen"); return new UserFieldFunction(); }
    public void removeObjects(FieldFunction... weg) {
        for (FieldFunction f : weg) Attrappe.merke("feldfunktion_entfernen " + f.getPresentationName());
    }
    public FieldFunction getFunction(String name) {
        if (name.equals("PressureCoefficient")) {
            String s = Attrappe.szenario();
            double v = s.equals("bezug_15") || s.equals("cp_15") ? 15.0 : 16.0;
            double rho = s.equals("cp_dichte") ? 1.18415 : 1.225;   // Star-CCM+-Vorgabe fuer Luft
            return new PressureCoefficientFunction(v, rho);
        }
        if (!name.equals("Centroid") && !name.equals("Position") && !name.equals("WallYplus")
                && !name.equals("WallShearStress"))
            throw new IllegalArgumentException("keine Feldfunktion " + name);
        return new FieldFunction(name);
    }
}
