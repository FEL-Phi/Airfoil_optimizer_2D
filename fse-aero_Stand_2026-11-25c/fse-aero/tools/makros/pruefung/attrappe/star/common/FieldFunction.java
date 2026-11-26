package star.common;
public class FieldFunction extends NamedObject {
    public FieldFunction(String n) { super(n); }
    public FieldFunction getComponentFunction(int i) { return new FieldFunction(getPresentationName() + "[" + i + "]"); }
}
