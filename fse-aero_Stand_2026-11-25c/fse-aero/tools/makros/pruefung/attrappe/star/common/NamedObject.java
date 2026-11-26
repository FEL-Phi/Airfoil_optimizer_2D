package star.common;
public class NamedObject extends star.base.neo.ClientServerObject {
    private String name;
    public NamedObject(String name) { this.name = name; }
    public String getPresentationName() { return name; }
    /** Nur fuer die Attrappe selbst: Namen setzen, ohne Eintrag im Protokoll. */
    public void attrappeName(String name) { this.name = name; }
    public void setPresentationName(String name) { Attrappe.merke("umbenennen " + this.name + " -> " + name); this.name = name; }
    @Override public String toString() { return name; }
}
