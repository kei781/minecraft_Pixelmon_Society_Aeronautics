package dev.psa.pixelmonfps.client;

import net.minecraftforge.client.ConfigScreenHandler;
import net.minecraftforge.fml.ModLoadingContext;
import net.minecraftforge.fml.loading.FMLPaths;

/** Client-only controls. Field render hooks read these every frame. */
public final class FieldVisualOptions {
    private static final String FILE_NAME = "psa-pixelmon-field-visuals.properties";
    private static volatile FieldVisualSettings settings = FieldVisualSettings.defaults();
    private static boolean registered;

    private FieldVisualOptions() {}

    public static synchronized void register() {
        if (registered) return;
        try {
            settings = FieldVisualSettings.load(FMLPaths.CONFIGDIR.get().resolve(FILE_NAME));
        } catch (RuntimeException failure) {
            settings = FieldVisualSettings.unavailable();
        }
        ModLoadingContext.get().registerExtensionPoint(
                ConfigScreenHandler.ConfigScreenFactory.class,
                () -> new ConfigScreenHandler.ConfigScreenFactory(FieldVisualConfigScreen::new));
        registered = true;
    }

    /** False by default: no field animation. Battle visuals override this in the render hooks. */
    public static boolean animateInField() { return settings.animation(); }

    /** False by default: no field shadow. Battle visuals override this in the render hooks. */
    public static boolean shadowsInField() { return settings.shadows(); }

    static boolean setAnimateInField(boolean enabled) { return settings.setAnimation(enabled); }
    static boolean setShadowsInField(boolean enabled) { return settings.setShadows(enabled); }
    static boolean hasReadError() { return settings.readError(); }
    static boolean hasWriteError() { return settings.writeError(); }
}
