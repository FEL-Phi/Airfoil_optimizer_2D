package star.common;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

public class RegionManager {
    public static RegionManager einzig;
    public final List<Region> regionen = new ArrayList<Region>();

    public RegionManager() {
        einzig = this;
        String s = Attrappe.szenario();
        if (s.equals("region_fluid")) {
            regionen.add(neueRegion("Fluid"));               // nach dem Aufraeumen umbenannt
        } else if (s.equals("region_unklar")) {
            regionen.add(neueRegion("Fluid_A"));
            regionen.add(neueRegion("Fluid_B"));
        } else {
            regionen.add(neueRegion("Fluid_Master"));
        }
        for (int k = 1; k <= Attrappe.anzahlKetten(); k++) regionen.add(neueRegion("Fluid_AOA_" + k));
    }

    private static Region neueRegion(String name) {
        Region r = new Region(name);
        for (String n : new String[] {"Inlet", "Outlet", "Top", "Ground", "Airfoil"})
            r.getBoundaryManager().raender.put(n, new Boundary(n, r));
        // Einstroemgeschwindigkeit am Inlet: fest 16 m/s - oder eine Tabelle
        ProfileMethod methode = Attrappe.szenario().equals("inlet_tabelle")
                ? new ProfileMethod() {} : new ConstantScalarProfileMethod(16.0);
        r.getBoundaryManager().raender.get("Inlet").getValues().werte
                .put(star.flow.VelocityMagnitudeProfile.class, new star.flow.VelocityMagnitudeProfile(methode));
        return r;
    }

    /** Die Region, in der gerechnet wird (in der Attrappe immer die erste). */
    public Region haupt() { return regionen.get(0); }
    public Collection<Region> getRegions() { return new ArrayList<Region>(regionen); }
    public Region getRegion(String name) {
        for (Region r : regionen) if (r.getPresentationName().equals(name)) return r;
        throw new IllegalArgumentException("keine Region " + name);
    }
}
