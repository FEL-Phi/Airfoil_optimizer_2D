package star.meshing;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

public class TransformsManager {
    public final List<TransformControl> liste = new ArrayList<TransformControl>();
    public String op = "Transform";
    public TransformControl getObject(String name) {
        for (TransformControl t : liste) if (t.getPresentationName().equals(name)) return t;
        throw new IllegalArgumentException("keine Transformation " + name);
    }
    public Collection<TransformControl> getObjects() { return new ArrayList<TransformControl>(liste); }
    public RotationControl createRotationControl() {
        RotationControl r = new RotationControl("Rotate " + (liste.size() + 1), liste.size() + 1, op, 0.0);
        liste.add(r);
        star.common.Attrappe.merke("neue Drehung in " + op);
        return r;
    }
    public TranslationControl createTranslationControl() {
        TranslationControl t = new TranslationControl("Translate " + (liste.size() + 1), liste.size() + 1,
                "verschiebung[" + op + "]", 0, 0, 0);
        liste.add(t);
        star.common.Attrappe.merke("neue Verschiebung in " + op);
        return t;
    }
}
