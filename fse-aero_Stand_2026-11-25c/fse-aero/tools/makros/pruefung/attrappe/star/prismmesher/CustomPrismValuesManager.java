package star.prismmesher;
import star.base.neo.ClientServerObject;
/**
 * [V19] Die eigenen Wandschicht-Werte einer Flaechen-Regel. Airfoil hat in
 * der Basis alles eingeschaltet (30 Schichten, 6 mm, 1.22, Gap Fill 25 %,
 * Mindestdicke 10 %, Schichtabbau 50 %); Boden nur Anzahl, Dicke, Streckung.
 * Das Makro importiert dieses Paket NICHT - es findet die Objekte ueber
 * getObjects() und den Klassennamen.
 */
public class CustomPrismValuesManager extends star.common.ConditionManager {
    public CustomPrismValuesManager(String regel) {
        boolean fluegel = regel.equals("Airfoil");
        kinder.add(new NumPrismLayers(regel, fluegel ? 30 : 10));
        kinder.add(new PrismThickness(regel, fluegel ? 6.0 : 3.0));
        kinder.add(new PrismLayerStretching(regel, fluegel ? 1.22 : 1.3));
        if (fluegel) {
            kinder.add(new PrismLayerReductionPercentage(regel));
            kinder.add(new PrismLayerMinimumThickness(regel));
            kinder.add(new PrismLayerGapFillPercentage(regel));
            kinder.add(new PrismLayerCoreLayerAspectRatio(regel));
        }
    }
    /** Fuer die Ausgabe der Attrappe: "NumPrismLayers=30 PrismThickness=6.000 ..." */
    public String text() {
        StringBuilder s = new StringBuilder();
        for (ClientServerObject k : kinder) {
            double w = k instanceof NumPrismLayers ? ((NumPrismLayers) k).getNumLayersValue().getValue()
                    : k instanceof PrismThickness ? ((PrismThickness) k).mm
                    : k instanceof PrismLayerStretching ? ((PrismLayerStretching) k).getStretchingQuantity().getValue()
                    : ((star.common.ScalarPhysicalQuantity) k).getValue();
            if (k instanceof PrismLayerCoreLayerAspectRatio && w == 0.0) continue;  // aus = nicht nennen
            s.append(s.length() == 0 ? "" : " ").append(k.getClass().getSimpleName()).append("=")
             .append(String.format(java.util.Locale.ROOT, k instanceof NumPrismLayers ? "%.0f" : "%.3f", w));
        }
        return s.toString();
    }
    public void wie(CustomPrismValuesManager vorlage) {
        for (int i = 0; i < kinder.size() && i < vorlage.kinder.size(); i++) {
            ClientServerObject a = kinder.get(i), b = vorlage.kinder.get(i);
            if (a instanceof NumPrismLayers) ((NumPrismLayers) a).still(((NumPrismLayers) b).getNumLayersValue().getValue());
            else if (a instanceof PrismThickness) ((PrismThickness) a).mm = ((PrismThickness) b).mm;
            else if (a instanceof PrismLayerStretching) ((PrismLayerStretching) a).still(((PrismLayerStretching) b).getStretchingQuantity().getValue());
            else if (a instanceof Prozent) ((Prozent) a).still(((Prozent) b).getValue());
            else ((PrismLayerCoreLayerAspectRatio) a).still(((PrismLayerCoreLayerAspectRatio) b).getValue());
        }
    }
}
