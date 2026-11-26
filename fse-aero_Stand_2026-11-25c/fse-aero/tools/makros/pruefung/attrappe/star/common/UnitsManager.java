package star.common;
public class UnitsManager {
    public Units getObject(String name) {
        if (!java.util.Arrays.asList("m", "mm", "m/s", "kg/m^3", "deg").contains(name)) throw new IllegalArgumentException("keine Einheit " + name);
        return new Units(name);
    }
}
