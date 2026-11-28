package dev.psa.pixelmonfps.client;

/** Marks the level pass so inventory and PC model previews retain their animations. */
public final class WorldRenderScope {
    private static int depth;

    private WorldRenderScope() {}

    public static void begin() { depth++; }

    public static void end() { if (depth > 0) depth--; }

    public static boolean active() { return depth > 0; }
}
