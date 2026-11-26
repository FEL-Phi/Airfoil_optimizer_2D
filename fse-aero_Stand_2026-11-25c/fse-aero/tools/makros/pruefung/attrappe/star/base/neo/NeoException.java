package star.base.neo;
/** [V25] Wie in Star-CCM+: Fehler des Servers, kommt als RuntimeException im Makro an. */
public class NeoException extends RuntimeException {
    public NeoException(String text) { super(text); }
}
