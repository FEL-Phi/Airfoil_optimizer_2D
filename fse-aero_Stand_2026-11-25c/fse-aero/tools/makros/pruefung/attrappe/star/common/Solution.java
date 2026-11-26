package star.common;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.List;
import star.meshing.CustomMeshControl;
import star.meshing.PartSurface;
import star.meshing.SimulationPartManager;

public class Solution {
    public void clearSolution() { Attrappe.merke("loesung_loeschen"); }
    /**
     * Wie im echten Star-CCM+ wuerde eine falsche Zuordnung hier noch nicht
     * auffallen - erst an falschen Zahlen. Die Attrappe prueft sie deshalb
     * ausdruecklich: Rand und Netz-Regel "Airfoil" muessen genau auf die
     * aktuellen Profilflaechen zeigen.
     */
    public void initializeSolution() {
        Attrappe.merke("initialisieren");
        List<PartSurface> profil = new ArrayList<PartSurface>();
        for (PartSurface f : SimulationPartManager.subtract.ergebnis.getPartSurfaces())
            if (f.getPresentationName().startsWith("Airfoil_Master")) profil.add(f);
        Collection<?> rand = RegionManager.einzig.haupt().getBoundaryManager()
                .getBoundary("Airfoil").getPartSurfaceGroup().getObjects();
        if (profil.isEmpty() || !new HashSet<Object>(rand).equals(new HashSet<Object>(profil)))
            throw new IllegalStateException("Rand Airfoil zeigt auf " + rand + ", das Profil ist " + profil);
        for (CustomMeshControl r : SimulationPartManager.netz.getCustomMeshControls().getObjects()) {
            if (!r.getPresentationName().equals("Airfoil")) continue;
            Collection<Object> ziele = r.getGeometryObjects().getObjects();
            if (!new HashSet<Object>(ziele).equals(new HashSet<Object>(profil)))
                throw new IllegalStateException("Netz-Regel Airfoil zeigt auf " + ziele + ", das Profil ist " + profil);
        }
    }
}
