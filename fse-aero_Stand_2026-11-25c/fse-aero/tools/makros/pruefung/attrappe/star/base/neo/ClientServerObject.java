package star.base.neo;
/** Oberklasse aller Objekte im Baum - hier nur fuer copyProperties ([V18] Ketten kopieren). */
public class ClientServerObject {
    /** Wie "Copy/Paste" im Baum: alle Einstellungen der Vorlage uebernehmen, der Name bleibt. */
    public void copyProperties(ClientServerObject vorlage) {
        throw new UnsupportedOperationException(
                "die Attrappe kann " + getClass().getSimpleName() + " nicht kopieren");
    }
}
