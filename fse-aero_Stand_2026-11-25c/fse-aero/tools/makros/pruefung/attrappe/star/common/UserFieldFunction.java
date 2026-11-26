package star.common;
/** Eigene Feldfunktion - die Attrappe merkt sich nur die Formel. */
public class UserFieldFunction extends FieldFunction {
    public String formel = "";
    public UserFieldFunction() { super("User Field Function 1"); }
    public void setFunctionName(String n) { Attrappe.merke("feldfunktion name " + n); }
    public void setDefinition(String d) { formel = d; Attrappe.merke("feldfunktion " + d); }
    public String getDefinition() { return formel; }
}
