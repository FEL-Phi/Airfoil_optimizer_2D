package star.base.report;
import star.common.Attrappe;
import star.common.BoundaryManager;
import star.common.RegionManager;
import star.flow.ForceCoefficientReport;
public class ReportManager {
    /**
     * Neue Basis (-Dbasis=v1): die Reports heissen Cl_Master, Cd_Master,
     * CpMin_Master, YPlusMax_Master - die alten Namen gibt es dort nicht.
     */
    public Report getReport(String name) {
        // [V18] vom Makro angelegte Reports (Kopien je Winkel, Messungen) gehen vor
        for (Report r : ANGELEGT) if (r.getPresentationName().equals(name)) return r;
        if (!Attrappe.basisV1()) return hole(name, name);
        // Die Reports der Basis sind feste Objekte - ein Monitor zeigt auf genau seinen Report.
        Report schon = BASIS.get(name);
        if (schon != null) return schon;
        Report r;
        if (name.equals("Cl_Master")) r = hole("Cl", name);
        else if (name.equals("Cd_Master")) r = hole("Cd", name);
        else if (name.equals("CpMin_Master")) {
            hole("Cp Min", name);                       // wirft im Szenario report_fehlt
            r = new MinReport(name, -4.2);
        } else if (name.equals("YPlusMax_Master")) r = new MaxReport(name, 0.93);
        else throw new IllegalArgumentException("kein Report " + name);
        BASIS.put(name, r);
        return r;
    }
    /** [V18] Vom Makro angelegte Reports und Monitore. */
    public static final java.util.List<Report> ANGELEGT = new java.util.ArrayList<Report>();
    public static final java.util.List<ReportMonitor> MONITORE = new java.util.ArrayList<ReportMonitor>();
    private static final java.util.Map<String, Report> BASIS = new java.util.HashMap<String, Report>();
    public ReportManager() { ANGELEGT.clear(); MONITORE.clear(); BASIS.clear(); }
    /** @param name wie in der alten Basis; @param anzeige so heisst der Report wirklich */
    private Report hole(String name, String anzeige) {
        Report r;
        try {
            r = holeAlt(name);
        } catch (IllegalArgumentException fehlt) {
            throw new IllegalArgumentException("kein Report " + anzeige);
        }
        r.attrappeName(anzeige);
        return r;
    }
    private Report holeAlt(String name) {
        int kette = name.indexOf("_AOA_");
        if (kette > 0) {
            String basis = name.substring(0, kette);
            String z = name.substring(kette);
            int k = Integer.parseInt(z.substring(5));
            if (k > Attrappe.anzahlKetten()) throw new IllegalArgumentException("kein Report " + name);
            BoundaryManager raender = RegionManager.einzig.getRegion("Fluid" + z).getBoundaryManager();
            if (basis.equals("Cl"))
                return new ForceCoefficientReport(name, -1.2, new double[] {0, 1, 0}, 16.0, 1.225, 1.0,
                        raender.getBoundary("Airfoil"));
            if (basis.equals("Cd"))
                return new ForceCoefficientReport(name, 0.08, new double[] {1, 0, 0}, 16.0, 1.225, 1.0,
                        raender.getBoundary("Airfoil"), raender.getBoundary("Ground"));
            if (basis.equals("Cp Min")) return new Report(name, -4.0 - k);
            if (basis.equals("YPlus Max") && k == 2) return new Report(name, 1.3);
            throw new IllegalArgumentException("kein Report " + name);
        }
        if (name.equals("YPlus Max copy") && Attrappe.anzahlKetten() >= 1) return new Report(name, 1.1);
        if (name.equals("YPlus Max")) return new Report(name, 0.93);
        if (name.equals("Cp Min")) {
            if (Attrappe.szenario().equals("report_fehlt")) throw new IllegalArgumentException("kein Report Cp Min");
            return new Report(name, -4.2);
        }
        if (name.equals("Cl") || name.equals("Cd")) {
            // So wie in der leeren Basis des Teams - nach den Korrekturen vom 11.11.2026
            String s = Attrappe.szenario();
            BoundaryManager raender = RegionManager.einzig.haupt().getBoundaryManager();
            double v = s.equals("bezug_15") ? 15.0 : 16.0;
            if (name.equals("Cl")) {
                double[] richtung = s.equals("cl_richtung") ? new double[] {0, -1, 0} : new double[] {0, 1, 0};
                return new ForceCoefficientReport(name, -1.2, richtung, v, 1.225, 1.0,
                        raender.getBoundary("Airfoil"));
            }
            Object[] teile = s.equals("cd_teile")
                    ? new Object[] {raender.getBoundary("Airfoil"), raender.getBoundary("Ground"),
                                    raender.getBoundary("Inlet"), raender.getBoundary("Outlet"),
                                    raender.getBoundary("Top")}
                    : new Object[] {raender.getBoundary("Airfoil")};
            return new ForceCoefficientReport(name, 0.085, new double[] {1, 0, 0}, v, 1.225, 1.0, teile);
        }
        throw new IllegalArgumentException("kein Report " + name);
    }
    public <T extends Report> T createReport(Class<T> art) {
        if (art == AreaAverageReport.class) { Attrappe.merke("flaechenmittel_anlegen"); return art.cast(new AreaAverageReport()); }
        if (art == ElementCountReport.class) {
            Report neu = new ElementCountReport();
            ANGELEGT.add(neu);
            Attrappe.merke("zellen_zaehlen");
            return art.cast(neu);
        }
        if (art == ForceCoefficientReport.class) {
            Report neu = new ForceCoefficientReport();
            ANGELEGT.add(neu);
            Attrappe.merke("kraftreport_anlegen");
            return art.cast(neu);
        }
        if (art != MinReport.class && art != MaxReport.class)
            throw new IllegalArgumentException("Attrappe kennt nur MinReport, MaxReport, "
                    + "ForceCoefficientReport und AreaAverageReport, nicht " + art.getSimpleName());
        Attrappe.merke("report_anlegen");
        Report neu = art == MinReport.class ? new MinReport() : new MaxReport();
        ANGELEGT.add(neu);
        return art.cast(neu);
    }
    public void removeObjects(Report... weg) {
        for (Report r : weg) { ANGELEGT.remove(r); Attrappe.merke("report_entfernen " + r.getPresentationName()); }
    }
}
