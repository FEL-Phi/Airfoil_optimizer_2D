package star.meshing;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import star.common.Attrappe;

/**
 * Die Teile der LEEREN Basis-Sim (11.11.2026): Luftblock, zwei
 * Verfeinerungsbloecke, die Ergebnisse von Subtract und Offset - aber kein
 * Profil. Im Szenario "platzhalter" liegt schon ein Profil aus Handarbeit drin.
 */
public class SimulationPartManager {
    public final List<GeometryPart> teile = new ArrayList<GeometryPart>();
    public static SubtractPartsOperation subtract;
    public static AutoMeshOperation2d netz;
    /** Zweiter Pfad wie AOA_1 in der Basis des Teams (Szenario aoa). */
    public static AutoMeshOperation2d netzAoa;
    public static TransformPartsOperation transform;
    /** [V18] Nur in der neuen Basis (-Dbasis=v1): Offset_Master und Badge_Master. */
    public static star.surfacetools.OffsetPartsOperation offset;
    public static PrepareFor2dOperation badge;
    /** [V18] Vom Makro kopierte Operationen, in der Reihenfolge des Anlegens. */
    public static final List<MeshOperation> KOPIEN = new ArrayList<MeshOperation>();
    public static CadPart platzhalter;
    /** Winkel-Ketten wie AOA_1 der Basis (Szenarien "sweep..."), Index 0 = AOA_1. */
    public static final List<TransformPartsOperation> KETTE_TRANSFORM = new ArrayList<TransformPartsOperation>();
    public static final List<SubtractPartsOperation> KETTE_SUBTRACT = new ArrayList<SubtractPartsOperation>();
    public static final List<AutoMeshOperation2d> KETTE_NETZ = new ArrayList<AutoMeshOperation2d>();
    private static SimulationPartManager einzig;
    static List<GeometryPart> alleTeile() { return einzig.teile; }

    public SimulationPartManager() {
        einzig = this;
        String s = Attrappe.szenario();
        MeshPart farfield = new MeshPart("Farfield", "Inlet", "Outlet", "Top", "Groud", "Front", "Back");
        teile.add(farfield);
        teile.add(new MeshPart("Refinement_1", "Body 1"));
        teile.add(new MeshPart("Refinement_2", "Body 1"));
        platzhalter = s.equals("platzhalter") ? new CadPart("Airfoil_Master", "Airfoil") : null;
        if (platzhalter != null) teile.add(platzhalter);
        subtract = new SubtractPartsOperation();
        subtract.eingaenge.objekte.add(farfield);
        if (platzhalter != null) subtract.eingaenge.objekte.add(platzhalter);
        subtract.ziel = farfield;
        teile.add(subtract.ergebnis);
        boolean v1 = Attrappe.basisV1();
        offset = v1 ? new star.surfacetools.OffsetPartsOperation("Offset_Master", "Offset") : null;
        badge = v1 ? new PrepareFor2dOperation("Badge_Master") : null;
        if (v1) {
            teile.addAll(offset.getOutputParts().teile);
            // Ecken wie in 2D_Basis_Frontfluegel_v1.sim
            teile.add(new SimpleBlockPart("Zone_Fluegel", new double[] {4.9, -0.01, -0.01}, new double[] {5.7, 0.4, 0.06}));
            teile.add(new SimpleBlockPart("Zone_Nachlauf", new double[] {5.7, -0.01, -0.01}, new double[] {7.0, 0.55, 0.06}));
            offset.getInputGeometryObjects().setQuery(abfrage(enthaelt("Airfoil_Master")));
            badge.getInputGeometryObjects().objekte.add(subtract.ergebnis);
            subtract.eingaenge.anfrage = abfrage(new star.base.query.CompoundPredicate(
                    star.base.query.CompoundOperator.Or,
                    java.util.Arrays.asList(enthaelt("Farfield"), enthaelt("Airfoil_Master"))));
        } else {
            teile.add(new MeshPart("Offset", "Offset"));
        }
        subtract.execute();
        transform = s.equals("ohne_transform") ? null
                : new TransformPartsOperation(Attrappe.master("Transform"),
                        new TranslationControl("Translate", 5.0, 0.08, 0.0));
        if (v1 && transform != null) {
            // wie in der Basis: Namensabfrage "enthaelt Airfoil_Master oder Refinement"
            transform.getInputGeometryObjects().setQuery(abfrage(new star.base.query.CompoundPredicate(
                    star.base.query.CompoundOperator.Or,
                    java.util.Arrays.asList(enthaelt("Airfoil_Master"), enthaelt("Refinement")))));
        }
        netz = new AutoMeshOperation2d(Attrappe.basisV1() ? "Mesh_Master" : "Automated Mesh (2D)");
        SurfaceCustomMeshControl profil = new SurfaceCustomMeshControl("Airfoil");
        SurfaceCustomMeshControl wind = new SurfaceCustomMeshControl("Windtunnel");
        for (PartSurface f : subtract.ergebnis.flaechen) {
            if (f.getPresentationName().startsWith("Airfoil_Master")) profil.getGeometryObjects().objekte.add(f);
            else if (f.getPresentationName().equals("Farfield.Groud") || f.getPresentationName().equals("Farfield.Top"))
                wind.getGeometryObjects().objekte.add(f);
        }
        netz.getCustomMeshControls().regeln.add(profil);
        netz.getCustomMeshControls().regeln.add(wind);
        if (v1) {
            // Die Netz-Regeln der Basis v1 (ausgelesen 15.11.2026): Airfoil mit
            // Abfrage, Windtunnel und Boden mit fester Auswahl, Refinement_1/2
            // mit Abfrage, VC_Fluegel/VC_Nachlauf mit festen Bloecken.
            profil.getGeometryObjects().setQuery(abfrage(enthaelt("Airfoil")));
            wind.getGeometryObjects().objekte.clear();
            SurfaceCustomMeshControl bodenRegel = new SurfaceCustomMeshControl("Boden");
            for (PartSurface f : subtract.ergebnis.flaechen) {
                String n = f.getPresentationName();
                if (n.equals("Farfield.Inlet") || n.equals("Farfield.Outlet") || n.equals("Farfield.Top"))
                    wind.getGeometryObjects().objekte.add(f);
                if (n.equals("Farfield.Groud")) bodenRegel.getGeometryObjects().objekte.add(f);
            }
            netz.getCustomMeshControls().regeln.add(bodenRegel);
            VolumeCustomMeshControl r1 = new VolumeCustomMeshControl("Refinement_1");
            r1.getGeometryObjects().setQuery(abfrage(new star.base.query.CompoundPredicate(
                    star.base.query.CompoundOperator.Or,
                    java.util.Arrays.asList(enthaelt("Refinement_1"), enthaelt("Offset")))));
            r1.getGeometryObjects().objekte.add(getPart("Offset"));
            r1.getGeometryObjects().objekte.add(getPart("Refinement_1"));
            VolumeCustomMeshControl r2 = new VolumeCustomMeshControl("Refinement_2");
            r2.getGeometryObjects().setQuery(abfrage(enthaelt("Refinement_2")));
            r2.getGeometryObjects().objekte.add(getPart("Refinement_2"));
            VolumeCustomMeshControl vf = new VolumeCustomMeshControl("VC_Fluegel");
            vf.getGeometryObjects().objekte.add(getPart("Zone_Fluegel"));
            VolumeCustomMeshControl vn = new VolumeCustomMeshControl("VC_Nachlauf");
            vn.getGeometryObjects().objekte.add(getPart("Zone_Nachlauf"));
            netz.getCustomMeshControls().regeln.addAll(java.util.Arrays.asList(r1, r2, vf, vn));
        }
        netz.getInputGeometryObjects().objekte.add(subtract.ergebnis);
        KETTE_TRANSFORM.clear(); KETTE_SUBTRACT.clear(); KETTE_NETZ.clear(); KOPIEN.clear();
        for (int k = 1; k <= star.common.Attrappe.anzahlKetten(); k++) {
            String z = "_AOA_" + k;
            // wie Laurenz' AOA_1: Drehung 5 Grad um (5 | 4 | 0), neue Teile
            RotationControl dreh = new RotationControl("Rotate", 1, "Transform" + z, 5.0);
            TransformPartsOperation tr = new TransformPartsOperation("Transform" + z,
                    !s.equals("sweep_ohne_neue_teile"), dreh);
            KETTE_TRANSFORM.add(tr);
            SubtractPartsOperation sub = new SubtractPartsOperation("Subtract" + z);
            sub.eingaenge.objekte.add(farfield);
            sub.ziel = farfield;
            teile.add(sub.ergebnis);
            KETTE_SUBTRACT.add(sub);
            AutoMeshOperation2d n = new AutoMeshOperation2d("Automated Mesh (2D)" + z);
            n.getInputGeometryObjects().objekte.add(sub.ergebnis);
            n.getCustomMeshControls().regeln.add(new SurfaceCustomMeshControl("Airfoil"));
            KETTE_NETZ.add(n);
        }
        netzAoa = null;
        if (s.equals("aoa")) {
            netzAoa = new AutoMeshOperation2d("Automated Mesh (2D)_AOA_1");
            netzAoa.getInputGeometryObjects().objekte.add(new MeshPart("Subtract_AOA_1"));
            netzAoa.getCustomMeshControls().regeln.add(new SurfaceCustomMeshControl("Airfoil"));
        }
        Attrappe.AUFRUFE.clear();
    }
    private static star.base.query.QueryPredicate enthaelt(String text) {
        return new star.base.query.NamePredicate(star.base.query.NameOperator.Contains, text);
    }
    private static star.base.query.Query abfrage(star.base.query.QueryPredicate p) {
        return new star.base.query.Query(p, star.base.query.Query.STANDARD_MODIFIERS);
    }
    public Collection<GeometryPart> getParts() { return new ArrayList<GeometryPart>(teile); }
    public GeometryPart getPart(String name) {
        for (GeometryPart p : teile) if (p.getPresentationName().equals(name)) return p;
        throw new IllegalArgumentException("kein Part " + name);
    }
    // wie im echten Star-CCM+ 2606 (ClientServerObjectManager.removeObjects)
    public void removeObjects(Collection<? extends GeometryPart> weg) {
        for (GeometryPart o : weg) {
            if (subtract.eingaenge.objekte.contains(o))
                throw new IllegalStateException("Part " + o + " haengt noch an Subtract - erst umhaengen, dann loeschen");
            teile.remove(o);
            Attrappe.merke("loeschen " + o);
        }
    }
    public void removeObjects(GeometryPart... weg) { removeObjects(Arrays.asList(weg)); }
    public void removeParts(Collection<? extends GeometryPart> weg) {
        for (GeometryPart o : weg) {
            if (o instanceof star.common.CompositePart && !((star.common.CompositePart) o).kinder.isEmpty())
                throw new IllegalStateException("Sammel-Part " + o + " ist nicht leer");
        }
        removeObjects(weg);
    }
}
