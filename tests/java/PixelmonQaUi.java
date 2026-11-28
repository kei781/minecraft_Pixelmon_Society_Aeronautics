package dev.psa.pixelmonqa;

import com.sun.tools.attach.VirtualMachine;
import java.io.Reader;
import java.lang.instrument.Instrumentation;
import java.lang.reflect.InvocationTargetException;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;
import java.util.Properties;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Executor;

/** Native screen actions limited to the marked, localhost-only Pixelmon QA game. */
public final class PixelmonQaUi {
    private static boolean allowed(String action) {
        return action.equals("pause") || action.equals("config-escape")
                || action.matches("click-[0-9]{1,4}-[0-9]{1,4}");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !args[0].matches("[1-9][0-9]*") || !allowed(args[1]))
            throw new IllegalArgumentException("Usage: PixelmonQaUi <owned QA PID> <pause|config-escape|click-X-Y>");
        UUID run = UUID.randomUUID();
        String jar = Path.of(PixelmonQaUi.class.getProtectionDomain().getCodeSource().getLocation().toURI()).toString();
        var vm = VirtualMachine.attach(args[0]);
        try { vm.loadAgent(jar, args[1] + "," + run); } finally { vm.detach(); }
        System.out.println("PSA_PIXELMON_QA_UI queued action=" + args[1] + " run=" + run);
    }

    public static void agentmain(String options, Instrumentation instrumentation) throws Exception {
        String[] parts = options.split(",", -1);
        if (parts.length != 2 || !allowed(parts[0])) throw new IllegalArgumentException("Invalid QA UI action");
        String action = parts[0]; UUID run = UUID.fromString(parts[1]);
        Path root = Path.of(System.getProperty("user.dir"));
        if (!Boolean.getBoolean("psa.modelAudit") || !Boolean.getBoolean("psa.pixelmonFpsProbe")
                || !Files.isRegularFile(root.resolve(".psa-disposable-qa"))
                || !Files.isRegularFile(root.resolve("psa-forge-client-profile.json"))
                || !Files.isRegularFile(root.resolve(".psa-qa-connect.properties")))
            throw new IllegalStateException("Explicit isolated QA game required");
        var properties = new Properties();
        try (Reader reader = Files.newBufferedReader(root.resolve(".psa-qa-connect.properties"))) {
            properties.load(reader);
        }
        if (!properties.stringPropertyNames().equals(Set.of("owner", "server", "common_sha256"))
                || !"psa-owned-native-connection".equals(properties.getProperty("owner"))
                || !"127.0.0.1:25573".equals(properties.getProperty("server"))
                || !properties.getProperty("common_sha256").matches("[a-f0-9]{64}"))
            throw new IllegalStateException("Exact QA target properties required");
        var matches = Arrays.stream(instrumentation.getAllLoadedClasses())
                .filter(type -> type.getName().equals("net.minecraft.client.Minecraft")).toList();
        if (matches.size() != 1) throw new IllegalStateException("Unique Minecraft class required");
        Class<?> minecraft = matches.get(0);
        Object client = minecraft.getMethod("m_91087_").invoke(null);
        Path folder = root.resolve("psa-qa-ui"); Files.createDirectories(folder);
        ((Executor) client).execute(() -> {
            try {
                Object level = minecraft.getField("f_91073_").get(client);
                Object player = minecraft.getField("f_91074_").get(client);
                if (level == null || player == null) throw new IllegalStateException("Connected QA world required");
                requireConnectedQaPeer(client);
                Object screen = minecraft.getField("f_91080_").get(client);
                ClassLoader loader = minecraft.getClassLoader();
                if (action.equals("pause")) {
                    if (screen != null) throw new IllegalStateException("World screen required before pause");
                    Class<?> screenType = loader.loadClass("net.minecraft.client.gui.screens.Screen");
                    Class<?> pauseType = loader.loadClass("net.minecraft.client.gui.screens.PauseScreen");
                    Object pause = pauseType.getConstructor(boolean.class).newInstance(true);
                    minecraft.getMethod("m_91152_", screenType).invoke(client, pause);
                    write(folder, run, action, "pause_screen_requested", null);
                } else if (action.equals("config-escape")) {
                    if (screen == null || !screen.getClass().getName().equals(
                            "dev.psa.pixelmonfps.client.FieldVisualConfigScreen"))
                        throw new IllegalStateException("Field visual config screen required for Escape");
                    boolean handled = (boolean) screen.getClass().getMethod("m_7933_",
                            int.class, int.class, int.class).invoke(screen, 256, 0, 0);
                    if (!handled) throw new IllegalStateException("Config screen did not handle Escape");
                    write(folder, run, action, "native_config_escape_requested", null);
                } else {
                    if (screen == null) throw new IllegalStateException("Allowed QA screen required");
                    String name = screen.getClass().getName();
                    Class<?> pauseType = loader.loadClass("net.minecraft.client.gui.screens.PauseScreen");
                    boolean allowedScreen = pauseType.isInstance(screen)
                            || name.equals("net.minecraftforge.client.gui.ModListScreen")
                            || name.equals("dev.psa.pixelmonfps.client.FieldVisualConfigScreen");
                    if (!allowedScreen) throw new IllegalStateException("Other screen click refused");
                    String[] coordinates = action.split("-");
                    int x = Integer.parseInt(coordinates[1]), y = Integer.parseInt(coordinates[2]);
                    int width = screen.getClass().getField("f_96543_").getInt(screen);
                    int height = screen.getClass().getField("f_96544_").getInt(screen);
                    if (x >= width || y >= height) throw new IllegalArgumentException("Click outside QA screen");
                    screen.getClass().getMethod("m_6375_", double.class, double.class, int.class)
                            .invoke(screen, (double) x, (double) y, 0);
                    write(folder, run, action, "native_screen_click_requested", null);
                }
            } catch (Throwable failure) {
                Throwable cause = failure instanceof InvocationTargetException ? failure.getCause() : failure;
                if (cause instanceof VirtualMachineError fatal) throw fatal;
                if (cause instanceof ThreadDeath fatal) throw fatal;
                write(folder, run, action, "failed", cause);
            }
        });
    }

    private static void requireConnectedQaPeer(Object client) throws Exception {
        Object server = client.getClass().getMethod("m_91089_").invoke(client);
        if (server == null || !"127.0.0.1:25573".equals(
                server.getClass().getField("f_105363_").get(server)))
            throw new IllegalStateException("Current server data is not isolated QA");
        Object listener = client.getClass().getMethod("m_91403_").invoke(client);
        if (listener == null) throw new IllegalStateException("No connected QA listener");
        Object connection = listener.getClass().getMethod("m_104910_").invoke(listener);
        Object address = connection.getClass().getMethod("m_129523_").invoke(connection);
        if (!(address instanceof InetSocketAddress remote) || remote.getPort() != 25573
                || remote.getAddress() == null
                || !"127.0.0.1".equals(remote.getAddress().getHostAddress()))
            throw new IllegalStateException("Actual network peer is not isolated QA");
    }

    private static void write(Path folder, UUID run, String action, String result, Throwable failure) {
        String error = failure == null ? "" : failure.getClass().getName();
        String json = "{\"run\":\"" + run + "\",\"action\":\"" + action + "\",\"result\":\"" + result
                + "\",\"error_class\":\"" + error + "\",\"scope\":\"disposable localhost QA screen only\"}\n";
        try { Files.writeString(folder.resolve(run + ".json"), json,
                StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE); }
        catch (Exception persistenceFailure) { System.err.println("PSA_PIXELMON_QA_UI_WRITE_FAILED " + run); }
    }
}
