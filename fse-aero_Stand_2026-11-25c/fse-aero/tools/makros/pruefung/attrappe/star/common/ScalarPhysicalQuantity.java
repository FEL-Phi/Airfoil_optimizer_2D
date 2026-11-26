package star.common;
/** Eine Zahl mit Einheit. In Star-CCM+ sind auch die Prozent-Einstellungen der Wandschichten solche Objekte. */
public class ScalarPhysicalQuantity extends star.base.neo.ClientServerObject {
    private double wert;
    private final String bezeichnung;
    public ScalarPhysicalQuantity(double wert) { this(wert, "setze"); }
    public ScalarPhysicalQuantity(double wert, String bezeichnung) { this.wert = wert; this.bezeichnung = bezeichnung; }
    public double getSIValue() { return wert; }
    public double getValue() { return wert; }
    /** [V19] Wert in der eingestellten Einheit setzen. */
    public void setValue(double neu) {
        pruefen(neu);
        wert = neu;
        Attrappe.merke(bezeichnung + " " + neu);
    }
    public void setValueAndUnits(double neu, Units einheit) {
        if (einheit == null) throw new IllegalArgumentException("ohne Einheit");
        pruefen(neu);
        wert = neu;
        Attrappe.merke(bezeichnung + " " + neu + " " + einheit.getPresentationName());
    }
    /** Unterklassen mit Wertebereich (Prozent) melden sich hier. */
    protected void pruefen(double neu) { }
}
