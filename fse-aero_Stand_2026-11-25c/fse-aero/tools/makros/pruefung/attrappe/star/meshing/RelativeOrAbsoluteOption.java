package star.meshing;
public class RelativeOrAbsoluteOption {
    private final PartsRelativeOrAbsoluteSize groesse;
    RelativeOrAbsoluteOption(PartsRelativeOrAbsoluteSize g) { groesse = g; }
    public void setToAbsolute() { if (groesse != null) groesse.absolut(); }
}
