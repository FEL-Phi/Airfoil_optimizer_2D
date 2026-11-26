package star.vis;
import java.io.FileWriter;
import java.io.IOException;
import star.common.Attrappe;
import star.common.NamedObject;
public class Scene extends NamedObject {
    private final CurrentView ansicht;
    private final DisplayerManager darstellungen = new DisplayerManager();
    public Scene(String n) { super(n); ansicht = new CurrentView(n); }
    /** [V21] */
    public DisplayerManager getDisplayerManager() { return darstellungen; }
    public CurrentView getCurrentView() { return ansicht; }
    public void printAndWait(String pfad, int vergroesserung, int breite, int hoehe, boolean a, boolean b) {
        if (Attrappe.szenario().equals("bild_kaputt")) throw new IllegalStateException("kein OpenGL");
        Attrappe.merke("bild " + new java.io.File(pfad).getName() + " " + breite + "x" + hoehe);
        // [V21] was die Szene beim Bild zeigt
        StringBuilder z = new StringBuilder();
        for (DisplayerBase d : darstellungen.alle)
            if (d instanceof Displayer) for (NamedObject o : ((Displayer) d).getInputParts().getObjects())
                z.append(o instanceof star.common.Boundary
                        ? ((star.common.Boundary) o).getRegion().getPresentationName() + "." + o.getPresentationName()
                        : o.getPresentationName()).append(' ');
        java.io.File f = new java.io.File(pfad);
        Attrappe.merke("zeigt " + f.getParentFile().getName() + "/" + f.getName() + ": " + z.toString().trim());
        if (Attrappe.szenario().equals("kein_jpeg") && pfad.endsWith(".jpg"))
            throw new IllegalStateException("Format jpg unbekannt");
        try { FileWriter w = new FileWriter(pfad); w.write("bild"); w.close(); }
        catch (IOException e) { throw new RuntimeException(e); }
    }
}
