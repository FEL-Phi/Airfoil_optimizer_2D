package star.common;

import java.util.HashMap;
import java.util.Map;
import star.base.report.ReportManager;
import star.meshing.MeshOperationManager;
import star.meshing.MeshPipelineController;
import star.meshing.PartImportManager;
import star.meshing.PartSurface;
import star.meshing.SimulationPartManager;
import star.vis.SceneManager;

public class Simulation extends NamedObject {
    private final Map<Class<?>, Object> manager = new HashMap<Class<?>, Object>();
    private final SimulationIterator iterator = new SimulationIterator();
    private final Solution loesung = new Solution();
    private final RegionManager regionen = new RegionManager();
    private final SolverStoppingCriterionManager kriterien = new SolverStoppingCriterionManager(iterator);
    private final PlotManager plots = new PlotManager();
    private final ReportManager reports = new ReportManager();
    private final SceneManager szenen = new SceneManager();
    private final UnitsManager einheiten = new UnitsManager();
    private final FieldFunctionManager funktionen = new FieldFunctionManager();

    public Simulation() {
        super("basis");
        SimulationPartManager parts = new SimulationPartManager();
        manager.put(SimulationPartManager.class, parts);
        manager.put(PartImportManager.class, new PartImportManager(parts));
        manager.put(MeshOperationManager.class, new MeshOperationManager(parts));
        manager.put(MeshPipelineController.class, new MeshPipelineController(regionen));
        // Szenario "platzhalter": Jemand hat von Hand schon ein Profil
        // eingesetzt und zugeordnet - das Makro muss es ersetzen.
        if (SimulationPartManager.platzhalter != null) {
            for (PartSurface f : SimulationPartManager.subtract.ergebnis.getPartSurfaces())
                if (f.getPresentationName().startsWith("Airfoil_Master"))
                    regionen.haupt().getBoundaryManager().getBoundary("Airfoil").getPartSurfaceGroup().objekte.add(f);
        }
        kriterien.reports = reports;
        if (Attrappe.basisV1()) {
            Region master = regionen.haupt();
            master.getPartGroup().teile.add(SimulationPartManager.subtract.ergebnis);
            for (Boundary b : master.getBoundaryManager().getBoundaries()) {
                String n = b.getPresentationName();
                String text = n.equals("Ground") ? "Groud" : n;       // der Tippfehler der Basis
                b.getPartSurfaceGroup().anfrage = new star.base.query.Query(
                        new star.base.query.NamePredicate(star.base.query.NameOperator.Contains, text),
                        star.base.query.Query.STANDARD_MODIFIERS);
                if (n.equals("Airfoil")) continue;
                for (PartSurface f : SimulationPartManager.subtract.ergebnis.getPartSurfaces())
                    if (f.getPresentationName().equals("Farfield." + text)) b.getPartSurfaceGroup().objekte.add(f);
            }
        }
        Attrappe.AUFRUFE.clear();
    }

    @SuppressWarnings("unchecked")
    public <T> T get(Class<T> art) { return (T) manager.get(art); }
    public void println(String text) { System.out.println(text); }
    public SimulationIterator getSimulationIterator() { return iterator; }
    public Solution getSolution() { return loesung; }
    public RegionManager getRegionManager() { return regionen; }
    private final RepresentationManager darstellungen = new RepresentationManager(regionen);
    public RepresentationManager getRepresentationManager() { return darstellungen; }
    public SolverStoppingCriterionManager getSolverStoppingCriterionManager() { return kriterien; }
    public PlotManager getPlotManager() { return plots; }
    public ReportManager getReportManager() { return reports; }
    private final star.base.report.MonitorManager monitore = new star.base.report.MonitorManager();
    public star.base.report.MonitorManager getMonitorManager() { return monitore; }
    public SceneManager getSceneManager() { return szenen; }
    public UnitsManager getUnitsManager() { return einheiten; }
    public FieldFunctionManager getFieldFunctionManager() { return funktionen; }
    private final TableManager tabellen = new TableManager();
    public TableManager getTableManager() { return tabellen; }
    public void saveState(String pfad) { Attrappe.merke("speichern " + new java.io.File(pfad).getName()); }
}
