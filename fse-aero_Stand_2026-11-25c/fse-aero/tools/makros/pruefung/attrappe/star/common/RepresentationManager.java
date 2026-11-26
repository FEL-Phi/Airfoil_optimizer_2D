package star.common;
/**
 * [V18] Region duplizieren - wie in der Aufnahme vom 15.11.2026: Die Kopie
 * heisst "<Name> copy", hat dieselben Raender mit denselben Einstellungen,
 * aber KEINE Teile und KEINE Flaechen (und keine Namensabfragen).
 */
public class RepresentationManager {
    private final RegionManager regionen;
    public RepresentationManager(RegionManager regionen) { this.regionen = regionen; }
    public Region duplicateRegion(Region vorlage) {
        Region neu = new Region(vorlage.getPresentationName() + " copy");
        for (Boundary b : vorlage.getBoundaryManager().getBoundaries()) {
            Boundary kopie = new Boundary(b.getPresentationName(), neu);
            kopie.getValues().werte.putAll(b.getValues().werte);
            neu.getBoundaryManager().raender.put(b.getPresentationName(), kopie);
        }
        regionen.regionen.add(neu);
        Attrappe.merke("region_kopieren " + vorlage.getPresentationName());
        return neu;
    }
}
