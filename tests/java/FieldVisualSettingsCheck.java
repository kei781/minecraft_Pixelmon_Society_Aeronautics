package dev.psa.pixelmonfps.client;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;

/** Runs the Minecraft-free settings contract with a JDK 17 compiler and runtime. */
public final class FieldVisualSettingsCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void offWithReadError(Path file, String content, String message) throws Exception {
        Files.writeString(file, content, StandardCharsets.UTF_8);
        FieldVisualSettings result = FieldVisualSettings.load(file);
        check(result.readError() && !result.animation() && !result.shadows(), message);
    }

    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        Path directory = root.resolve("config");
        Path file = directory.resolve("psa-pixelmon-field-visuals.properties");

        FieldVisualSettings settings = FieldVisualSettings.load(file);
        check(!settings.animation() && !settings.shadows() && !settings.readError(),
                "missing file must default to OFF/OFF without an error");
        check(settings.setAnimation(true), "animation save failed");
        check(settings.animation() && !settings.shadows(), "animation must change independently");
        FieldVisualSettings reloaded = FieldVisualSettings.load(file);
        check(reloaded.animation() && !reloaded.shadows(),
                "animation choice must survive relaunch");
        check(settings.setShadows(true), "shadow save failed");
        check(settings.animation() && settings.shadows(), "shadow must change independently");
        check(settings.setAnimation(false), "animation reset failed");
        settings = FieldVisualSettings.load(file);
        check(!settings.animation() && settings.shadows() && !settings.readError(),
                "independent choices must survive relaunch");

        offWithReadError(file, "animation_in_field=true\n", "missing shadows key must be safe");
        offWithReadError(file, "shadows_in_field=true\n", "missing animation key must be safe");
        offWithReadError(file, "animation_in_field=TRUE\nshadows_in_field=true\n",
                "uppercase TRUE must be rejected");
        offWithReadError(file, "animation_in_field=true \nshadows_in_field=true\n",
                "trailing whitespace must be rejected");
        Files.delete(file);
        Files.createDirectory(file);
        FieldVisualSettings unreadable = FieldVisualSettings.load(file);
        check(unreadable.readError() && !unreadable.animation() && !unreadable.shadows(),
                "read failure must be safe");
        Files.delete(file);

        settings = FieldVisualSettings.load(file);
        check(settings.setAnimation(true), "save before write failure failed");
        byte[] priorFile = Files.readAllBytes(file);
        boolean priorAnimation = settings.animation();
        boolean priorShadows = settings.shadows();
        Files.setPosixFilePermissions(directory, PosixFilePermissions.fromString("r-xr-xr-x"));
        try {
            check(!settings.setShadows(true), "read-only directory must reject the save");
            check(settings.writeError(), "write failure must be reported");
            check(settings.animation() == priorAnimation && settings.shadows() == priorShadows,
                    "write failure must leave both live choices unchanged");
            check(java.util.Arrays.equals(Files.readAllBytes(file), priorFile),
                    "write failure must leave the prior file intact");
        } finally {
            Files.setPosixFilePermissions(directory, PosixFilePermissions.fromString("rwxr-xr-x"));
        }
        check(settings.setShadows(true) && !settings.writeError(),
                "successful retry must clear write error");
        settings = FieldVisualSettings.load(file);
        check(settings.animation() && settings.shadows(), "retry choices must survive relaunch");
        System.out.println("FIELD_VISUAL_SETTINGS_OK");
    }
}
