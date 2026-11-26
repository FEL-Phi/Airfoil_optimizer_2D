package star.common;
/** [V19] Eine ganze Zahl im Baum (z. B. Anzahl der Wandschichten). Gesetzt wird ueber getQuantity(). */
public class IntegerValue extends star.base.neo.ClientServerObject {
    private final ScalarPhysicalQuantity zahl;
    public IntegerValue(int wert, String bezeichnung) { zahl = new ScalarPhysicalQuantity(wert, bezeichnung); }
    public ScalarPhysicalQuantity getQuantity() { return zahl; }
    public int getValue() { return (int) Math.round(zahl.getValue()); }
}
