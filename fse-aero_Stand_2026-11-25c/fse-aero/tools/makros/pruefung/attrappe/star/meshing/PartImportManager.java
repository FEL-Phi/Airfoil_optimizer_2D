package star.meshing;
import java.io.File;
import star.common.Attrappe;
public class PartImportManager {
    private final SimulationPartManager teile;
    public PartImportManager(SimulationPartManager t) { teile = t; }
    public void importCadPart(String pfad, String kanten, double winkel, int dichte,
                              boolean a, double toleranz, boolean b, boolean c) {
        if (!new File(pfad).isFile()) throw new IllegalArgumentException("Datei fehlt: " + pfad);
        String stamm = new File(pfad).getName().replace(".step", "");
        Attrappe.merke("import " + new File(pfad).getName());
        if (Attrappe.szenario().equals("sammelpart")) {
            // wie Star-CCM+ 2606 beim Slat-Fluegel (12.11.2026): ein CompositePart mit 4 CadParts
            star.common.CompositePart sammel = new star.common.CompositePart(stamm);
            for (int i = 1; i <= 4; i++) {
                CadPart k = new CadPart("Open CASCADE STEP translator 8.0 1." + i, "Face 1", "Face 2");
                k.eltern = sammel;
                sammel.kinder.add(k);
            }
            teile.teile.add(sammel);
            return;
        }
        int anzahl = Attrappe.szenario().equals("mehrteilig") ? 3 : 1;
        for (int i = 1; i <= anzahl; i++)
            teile.teile.add(new CadPart(stamm + (anzahl > 1 ? " " + i : ""), "Face 1", "Face 2", "Face 3", "Face 4"));
    }
}
