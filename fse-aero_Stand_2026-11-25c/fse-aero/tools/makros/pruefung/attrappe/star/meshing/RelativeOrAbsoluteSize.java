package star.meshing;
import star.common.Units;
/**
 * [V19] Die zweite Sorte "relativ oder absolut" in Star-CCM+ (neben
 * PartsRelativeOrAbsoluteSize). In der Attrappe gibt es kein Objekt davon;
 * die Klasse ist da, weil das Makro beide Sorten bedienen kann.
 */
public class RelativeOrAbsoluteSize extends star.base.neo.ClientServerObject {
    public RelativeOrAbsoluteOption getRelativeOrAbsoluteOption() { return new RelativeOrAbsoluteOption(null); }
    public void setAbsoluteSize(double wert, Units einheit) { }
    public Object getAbsoluteSizeValue() { return null; }
}
