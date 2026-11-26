package star.meshing;

import star.common.*;

public class TransformPartsOperation extends MeshOperation {
    private final TransformsManager steuerungen = new TransformsManager();
    private boolean neueTeile;
    public TransformPartsOperation(String n, TransformControl... s) { this(n, false, s); }
    public TransformPartsOperation(String n, boolean neueTeile, TransformControl... s) {
        super(n);
        this.neueTeile = neueTeile;
        steuerungen.op = n;
        for (TransformControl t : s) steuerungen.liste.add(t);
    }
    public TransformsManager getTransforms() { return steuerungen; }
    public boolean getCreateNewOutputParts() { return neueTeile; }
    public void setCreateNewOutputParts(boolean b) { neueTeile = b; star.common.Attrappe.merke("neue_teile[" + getPresentationName() + "] " + b); }
    /** [V18] Beim Kopieren kommen die Steuerungen mit ihren Werten mit (auch "Translate" der Vorlage). */
    @Override public void copyProperties(star.base.neo.ClientServerObject vorlage) {
        super.copyProperties(vorlage);
        TransformPartsOperation v = (TransformPartsOperation) vorlage;
        neueTeile = v.neueTeile;
        steuerungen.liste.clear();
        String op = getPresentationName();
        steuerungen.op = op;
        for (TransformControl t : v.steuerungen.liste) {
            TransformControl neu;
            if (t instanceof TranslationControl) {
                double[] w = ((TranslationControl) t).getTranslationVector().werte();
                neu = new TranslationControl(t.getPresentationName(), t.getIndex(), "verschiebung[" + op + "]", w[0], w[1], w[2]);
            } else {
                RotationControl r = (RotationControl) t;
                neu = new RotationControl(t.getPresentationName(), t.getIndex(), op, r.getAngle().getSIValue());
            }
            steuerungen.liste.add(neu);
        }
    }
    /** Die Verschiebung in Metern (0, wenn keine eingetragen ist). */
    public double[] verschiebung() {
        for (TransformControl t : steuerungen.liste)
            if (t instanceof TranslationControl && t.an()) return ((TranslationControl) t).getTranslationVector().werte();
        return new double[] {0, 0, 0};
    }
    public RotationControl drehung() {
        for (TransformControl t : steuerungen.liste)
            if (t instanceof RotationControl && t.an()) return (RotationControl) t;
        return null;
    }
}
