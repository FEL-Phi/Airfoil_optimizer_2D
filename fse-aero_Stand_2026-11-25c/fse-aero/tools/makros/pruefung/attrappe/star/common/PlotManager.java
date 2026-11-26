package star.common;
public class PlotManager {
    /** [V18] Vom Makro angelegte Monitor-Plots. */
    public final java.util.List<String> angelegt = new java.util.ArrayList<String>();
    /** Namen wie in der Basis-Sim vom 28.10.2026 ("Cl Monitor", nicht "Cl Monitor Plot"). */
    public StarPlot getPlot(String name) {
        if (angelegt.contains(name)) return new StarPlot(name);
        // [V23] Residuenplot der Basis (fehlt im Szenario "ohne_residuen")
        if (name.equals("Residuals") && !Attrappe.szenario().equals("ohne_residuen")) return new ResidualPlot(name);
        if (name.matches("C[ld]_AOA_\\d+ Monitor Plot")
                && Integer.parseInt(name.replaceAll("\\D+", " ").trim().split(" ")[0]) <= Attrappe.anzahlKetten())
            return new StarPlot(name);
        if (!name.equals("Cl Monitor") && !name.equals("Cd Monitor"))
            throw new IllegalArgumentException("kein Plot " + name);
        return new StarPlot(name);
    }
    /** [V18] "Create Monitor and Plot from Report". */
    public StarPlot createMonitorPlot(java.util.Collection<star.base.report.Monitor> monitore, String name) {
        if (monitore.isEmpty()) throw new IllegalArgumentException("Plot ohne Monitor");
        angelegt.add(name);
        Attrappe.merke("plot_anlegen " + name + " " + monitore);
        return new StarPlot(name);
    }
    /** [V23] Alle Plots der Basis: Cl, Cd und (ausser in "ohne_residuen") die Residuen. */
    public java.util.Collection<StarPlot> getPlots() {
        java.util.List<StarPlot> alle = new java.util.ArrayList<StarPlot>();
        alle.add(new StarPlot("Cl Monitor"));
        alle.add(new StarPlot("Cd Monitor"));
        for (String n : angelegt) alle.add(new StarPlot(n));
        if (!Attrappe.szenario().equals("ohne_residuen")) alle.add(new ResidualPlot("Residuals"));
        return alle;
    }
}
