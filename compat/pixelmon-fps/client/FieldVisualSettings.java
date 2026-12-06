package dev.psa.pixelmonfps.client;

import java.io.IOException;
import java.io.Reader;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.util.Properties;

/** The two client choices, written together before either live value changes. */
final class FieldVisualSettings {
    private final Path file;
    private volatile boolean animation;
    private volatile boolean shadows;
    private volatile boolean readError;
    private volatile boolean writeError;

    private FieldVisualSettings(Path file) {
        this.file = file;
    }

    static FieldVisualSettings defaults() {
        return new FieldVisualSettings(null);
    }

    static FieldVisualSettings unavailable() {
        FieldVisualSettings result = defaults();
        result.readError = true;
        return result;
    }

    static FieldVisualSettings load(Path file) {
        FieldVisualSettings result = new FieldVisualSettings(file);
        try {
            if (!Files.exists(file)) return result;
            try (Reader input = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
                Properties values = new Properties();
                values.load(input);
                boolean loadedAnimation = parse(values, "animation_in_field");
                boolean loadedShadows = parse(values, "shadows_in_field");
                result.animation = loadedAnimation;
                result.shadows = loadedShadows;
            }
        } catch (IOException | IllegalArgumentException | SecurityException failure) {
            // Safe default: a malformed/unreadable file cannot enable either effect.
            result.readError = true;
        }
        return result;
    }

    private static boolean parse(Properties values, String key) {
        String value = values.getProperty(key);
        if ("true".equals(value)) return true;
        if ("false".equals(value)) return false;
        throw new IllegalArgumentException("Invalid field visual setting");
    }

    boolean animation() { return animation; }
    boolean shadows() { return shadows; }
    boolean readError() { return readError; }
    boolean writeError() { return writeError; }

    synchronized boolean setAnimation(boolean enabled) {
        return persist(enabled, shadows);
    }

    synchronized boolean setShadows(boolean enabled) {
        return persist(animation, enabled);
    }

    private boolean persist(boolean nextAnimation, boolean nextShadows) {
        if (file == null) {
            writeError = true;
            return false;
        }
        Path temporary = null;
        try {
            Path directory = file.getParent();
            Files.createDirectories(directory);
            temporary = Files.createTempFile(directory, ".psa-field-visuals-", ".tmp");
            byte[] content = ("animation_in_field=" + nextAnimation + "\n"
                    + "shadows_in_field=" + nextShadows + "\n").getBytes(StandardCharsets.UTF_8);
            try (FileChannel output = FileChannel.open(temporary,
                    StandardOpenOption.WRITE, StandardOpenOption.TRUNCATE_EXISTING)) {
                ByteBuffer buffer = ByteBuffer.wrap(content);
                while (buffer.hasRemaining()) output.write(buffer);
                output.force(true);
            }
            Files.move(temporary, file, StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING);
            animation = nextAnimation;
            shadows = nextShadows;
            readError = false;
            writeError = false;
            return true;
        } catch (IOException | SecurityException failure) {
            writeError = true;
            return false;
        } finally {
            if (temporary != null) {
                try { Files.deleteIfExists(temporary); }
                catch (IOException | SecurityException ignored) { /* Keep the real config intact. */ }
            }
        }
    }
}
