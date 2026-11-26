import star.common.Attrappe;
import star.common.Boundary;
import star.common.NamedObject;
import star.common.Region;
import star.common.SolverStoppingCriterion;
import star.common.MonitorIterationStoppingCriterion;
import star.base.report.Report;
import star.base.report.ReportManager;
import star.base.report.ReportMonitor;
import star.meshing.AutoMeshOperation;
import star.meshing.CustomMeshControl;
import star.meshing.GeometryPart;
import star.meshing.MeshOperation;
import star.meshing.MeshOperationManager;
import star.meshing.PartSurface;
import star.meshing.SimulationPartManager;
import star.meshing.TransformPartsOperation;

/**
 * NUR ZUM PRUEFEN OHNE STAR-CCM+.
 *
 * Laesst FseFall.java gegen die Attrappe in attrappe/ laufen und schreibt
 * danach auf, was das Makro in welcher Reihenfolge getan hat. Gestartet
 * wird es von tools/pruefe_makro.py - von Hand braucht man es nicht.
 */
public class PruefeFseFall {
    private static SimulationPartManager teile;

    public static void main(String[] argumente) {
        macro.FseFall makro = new macro.FseFall();
        makro.execute();
        System.out.println("AUFRUFE");
        for (String a : Attrappe.AUFRUFE) {
            System.out.println("  " + a);
        }
        System.out.println("TEILE");
        teile = makro.getActiveSimulation().get(SimulationPartManager.class);
        for (GeometryPart p : teile.getParts()) {
            System.out.println("  " + p.getPresentationName() + " " + p.getPartSurfaces());
        }
        if (SimulationPartManager.KOPIEN.isEmpty() && !Attrappe.basisV1()) {
            return;
        }
        // [V18] Wie die Simulation am Ende verdrahtet ist - jede Flaeche mit
        // dem Teil, zu dem sie gehoert ("Subtract_AOA_01/Farfield.Groud").
        System.out.println("VERDRAHTUNG");
        star.common.Simulation sim = makro.getActiveSimulation();
        for (MeshOperation op : sim.get(MeshOperationManager.class).getObjects()) {
            String zusatz = op instanceof TransformPartsOperation
                    ? " neue_teile=" + ((TransformPartsOperation) op).getCreateNewOutputParts() : "";
            if (op instanceof star.surfacetools.OffsetPartsOperation) {
                zusatz = String.format(java.util.Locale.ROOT, " abstand=%.1f mm",
                        1000.0 * ((star.surfacetools.OffsetPartsOperation) op).getDistance().getSIValue());
            }
            System.out.println("  op " + op.getPresentationName() + " <- " + liste(op.getInputGeometryObjects().objekte)
                    + (op.getInputGeometryObjects().anfrage != null ? " ABFRAGE" : "")
                    + " -> " + liste(op.getOutputParts().teile) + zusatz);
            if (op instanceof AutoMeshOperation) {
                for (CustomMeshControl r : ((AutoMeshOperation) op).getCustomMeshControls().regeln) {
                    StringBuilder mm = new StringBuilder();
                    for (star.meshing.PartsRelativeOrAbsoluteSize g : r.getCustomValues().groessen.values()) {
                        if (!Double.isNaN(g.mm)) {
                            mm.append(String.format(java.util.Locale.ROOT, " %s=%.3f",
                                    g.getClass().getSimpleName(), g.mm));
                        }
                    }
                    System.out.println("  regel " + op.getPresentationName() + "/" + r.getPresentationName() + " <- "
                            + liste(r.getGeometryObjects().objekte)
                            + (r.getGeometryObjects().anfrage != null ? " ABFRAGE" : "")
                            + (r.getEnableControl() ? "" : " AUS"));
                    if (mm.length() > 0) {
                        System.out.println("  groesse " + op.getPresentationName() + "/" + r.getPresentationName() + mm);
                    }
                    if (r.getCustomValues().naehe != null) {
                        System.out.println(String.format(java.util.Locale.ROOT, "  naehe %s/%s punkte=%.0f richtung=%s untergrenze=%.3f mm",
                                op.getPresentationName(), r.getPresentationName(), r.getCustomValues().naehe.punkte,
                                r.getCustomValues().naehe.getSearchDirection(),
                                1000.0 * r.getCustomValues().naehe.getFloor().getSIValue()));
                    }
                    if (r.getCustomValues().prism != null) {
                        System.out.println("  prism " + op.getPresentationName() + "/" + r.getPresentationName()
                                + " " + r.getCustomValues().prism.text());
                    }
                }
            }
        }
        for (star.meshing.GeometryPart teil : sim.get(star.meshing.SimulationPartManager.class).getParts()) {
            if (teil instanceof star.meshing.SimpleBlockPart) {
                double[] a = ((star.meshing.SimpleBlockPart) teil).getCorner1().werte();
                double[] b = ((star.meshing.SimpleBlockPart) teil).getCorner2().werte();
                System.out.println(String.format(java.util.Locale.ROOT,
                        "  block %s (%.3f, %.3f, %.3f) - (%.3f, %.3f, %.3f)", teil.getPresentationName(),
                        a[0], a[1], a[2], b[0], b[1], b[2]));
            }
        }
        for (Region r : sim.getRegionManager().getRegions()) {
            System.out.println("  region " + r.getPresentationName() + " <- " + liste(r.getPartGroup().teile)
                    + (r.getPartGroup().anfrage != null ? " ABFRAGE" : ""));
            for (Boundary b : r.getBoundaryManager().getBoundaries()) {
                System.out.println("  rand " + r.getPresentationName() + "/" + b.getPresentationName() + " <- "
                        + liste(b.getPartSurfaceGroup().objekte)
                        + (b.getPartSurfaceGroup().anfrage != null ? " ABFRAGE" : ""));
            }
        }
        for (Report r : ReportManager.ANGELEGT) {
            Object parts = r instanceof star.flow.ForceCoefficientReport
                    ? liste(((star.flow.ForceCoefficientReport) r).getParts().objekte)
                    : r instanceof star.base.report.MinMaxReportBase
                        ? liste(((star.base.report.MinMaxReportBase) r).getParts().objekte) : "?";
            System.out.println("  report " + r.getPresentationName() + " [" + r.getClass().getSimpleName() + "] <- " + parts);
        }
        for (ReportMonitor m : ReportManager.MONITORE) {
            System.out.println("  monitor " + m.getPresentationName() + " <- " + m.getReport());
        }
        for (String p : sim.getPlotManager().angelegt) {
            System.out.println("  plot " + p);
        }
        for (SolverStoppingCriterion k : sim.getSolverStoppingCriterionManager().getObjects()) {
            if (k instanceof MonitorIterationStoppingCriterion) {
                MonitorIterationStoppingCriterion m = (MonitorIterationStoppingCriterion) k;
                System.out.println("  kriterium " + k.getPresentationName() + " <- " + m.getMonitor()
                        + " std=" + m.stdAbw + " n=" + m.schritte);
            }
        }
    }

    /** Namen einer Auswahl; Flaechen mit ihrem Teil, Raender mit ihrer Region. */
    private static String liste(java.util.Collection<?> objekte) {
        java.util.List<String> namen = new java.util.ArrayList<String>();
        for (Object o : objekte) {
            if (o instanceof PartSurface) {
                String besitzer = "?";
                for (GeometryPart p : teile.getParts()) {
                    if (p.getPartSurfaces().contains(o)) {
                        besitzer = p.getPresentationName();
                    }
                }
                namen.add(besitzer + "/" + o);
            } else if (o instanceof Boundary) {
                namen.add(o + "@" + ((Boundary) o).getRegion());
            } else {
                namen.add(String.valueOf(o));
            }
        }
        java.util.Collections.sort(namen);
        return namen.toString();
    }
}
