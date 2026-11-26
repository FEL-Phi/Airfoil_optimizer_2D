package star.common;
public abstract class Table extends NamedObject {
    protected Table(String n) { super(n); }
    public abstract void extract();
    public abstract void export(String pfad, String trenner);
}
