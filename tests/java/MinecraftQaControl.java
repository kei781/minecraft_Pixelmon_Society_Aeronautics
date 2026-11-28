package dev.psa.qacontrol;

import com.sun.tools.attach.VirtualMachine;
import java.io.IOException;
import java.io.File;
import java.io.Reader;
import java.lang.instrument.Instrumentation;
import java.lang.reflect.Method;
import java.lang.reflect.InvocationTargetException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.UUID;
import java.util.Properties;
import java.util.Set;
import java.util.function.Consumer;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;

/** Local JDK attach helper for a deliberately opted-in, disposable Forge 1.20.1 client. */
public final class MinecraftQaControl {
    private static void validate(String action) {
        if (!action.equals("status") && !action.equals("reload") && !action.equals("stop")
                && !action.equals("screenshot") && !action.matches("starter-click-[0-9]{1,4}-[0-9]{1,4}"))
            throw new IllegalArgumentException("Allowed actions: status, reload, stop, screenshot, starter-click-X-Y");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !args[0].matches("[1-9][0-9]*"))
            throw new IllegalArgumentException("Usage: MinecraftQaControl <owned Minecraft PID> <status|reload|stop|screenshot|starter-click-X-Y>");
        validate(args[1]);
        var run = UUID.randomUUID();
        String jar = Path.of(MinecraftQaControl.class.getProtectionDomain().getCodeSource().getLocation().toURI()).toString();
        var vm = VirtualMachine.attach(args[0]);
        try { vm.loadAgent(jar, args[1] + "," + run); }
        finally { vm.detach(); }
        System.out.println("PSA_QA_CONTROL queued action=" + args[1] + " run=" + run);
    }

    public static void agentmain(String options, Instrumentation instrumentation) throws Exception {
        String[] parts = options.split(",", -1);
        if (parts.length != 2) throw new IllegalArgumentException("Invalid control options");
        String action = parts[0]; validate(action); UUID run = UUID.fromString(parts[1]);
        Path root = Path.of(System.getProperty("user.dir"));
        if (!Boolean.getBoolean("psa.modelAudit") || !Files.isRegularFile(root.resolve("psa-forge-client-profile.json")))
            throw new IllegalStateException("Client is not an opted-in PSA QA instance");
        if (action.equals("screenshot") || action.startsWith("starter-click-")) {
            Path connectionFile = root.resolve(".psa-qa-connect.properties");
            if (!Boolean.getBoolean("psa.pixelmonFpsProbe")
                    || !Files.isRegularFile(root.resolve(".psa-disposable-qa"))
                    || !Files.isRegularFile(connectionFile))
                throw new IllegalStateException("Isolated Pixelmon QA instance required");
            var properties = new Properties();
            try (Reader reader = Files.newBufferedReader(connectionFile)) { properties.load(reader); }
            if (!properties.stringPropertyNames().equals(Set.of("owner", "server", "common_sha256"))
                    || !"psa-owned-native-connection".equals(properties.getProperty("owner"))
                    || !"127.0.0.1:25573".equals(properties.getProperty("server"))
                    || !properties.getProperty("common_sha256").matches("[a-f0-9]{64}"))
                throw new IllegalStateException("Exact QA target properties required");
        }
        Class<?> minecraft = null;
        for (Class<?> type : instrumentation.getAllLoadedClasses()) {
            if (type.getName().equals("net.minecraft.client.Minecraft")) {
                if (minecraft != null) throw new IllegalStateException("Ambiguous Minecraft class");
                minecraft = type;
            }
        }
        if (minecraft == null) throw new IllegalStateException("Minecraft is not loaded");
        // Exact SRG names checked against the pinned Forge 1.20.1 mapping output.
        Object client = minecraft.getMethod("m_91087_").invoke(null);
        Method reload = minecraft.getMethod("m_91391_");
        Method stop = minecraft.getMethod("m_91395_");
        Path directory = root.resolve("psa-qa-control");
        Files.createDirectories(directory);
        ((Executor) client).execute(() -> {
            try {
                if (action.equals("reload")) {
                    var future = (CompletableFuture<?>) reload.invoke(client);
                    future.whenComplete((ignored, failure) ->
                            write(directory, run, action, failure == null ? "completed" : "failed", failure));
                } else if (action.equals("stop")) {
                    // This acknowledges the request only. Verify actual normal process exit separately.
                    stop.invoke(client);
                    write(directory, run, action, "stop_requested", null);
                } else if (action.equals("screenshot")) {
                    requireConnectedQaPeer(client);
                    ClassLoader loader = client.getClass().getClassLoader();
                    Object target = client.getClass().getMethod("m_91385_").invoke(client);
                    Class<?> renderTarget = loader.loadClass("com.mojang.blaze3d.pipeline.RenderTarget");
                    Class<?> screenshot = loader.loadClass("net.minecraft.client.Screenshot");
                    String filename = "psa-fps-screen-" + run + ".png";
                    Consumer<Object> callback = message -> {
                        Path image = root.resolve("screenshots").resolve(filename);
                        write(directory, run, action, Files.isRegularFile(image) ? filename : "missing", null);
                    };
                    screenshot.getMethod("m_92295_", File.class, String.class, renderTarget, Consumer.class)
                            .invoke(null, root.toFile(), filename, target, callback);
                } else if (action.startsWith("starter-click-")) {
                    requireConnectedQaPeer(client);
                    Object screen = client.getClass().getField("f_91080_").get(client);
                    if (screen == null || !screen.getClass().getName().equals(
                            "com.pixelmonmod.pixelmon.client.gui.starter.ChooseStarterScreen"))
                        throw new IllegalStateException("Real starter screen required");
                    String[] coordinates = action.split("-");
                    int x = Integer.parseInt(coordinates[2]), y = Integer.parseInt(coordinates[3]);
                    if (x > 4096 || y > 4096) throw new IllegalArgumentException("Click outside QA bounds");
                    screen.getClass().getMethod("m_6375_", double.class, double.class, int.class)
                            .invoke(screen, (double) x, (double) y, 0);
                    write(directory, run, action, "native_starter_screen_click_requested", null);
                } else {
                    // Report only the screen class, never player/account state.
                    Object screen = client.getClass().getField("f_91080_").get(client);
                    String screenClass = screen == null ? "none" : screen.getClass().getName();
                    String size = screen == null ? "" : ";width="
                            + screen.getClass().getField("f_96543_").getInt(screen) + ";height="
                            + screen.getClass().getField("f_96544_").getInt(screen);
                    write(directory, run, action, "completed;screen=" + screenClass + size, null);
                }
            } catch (Throwable failure) {
                Throwable cause = failure instanceof InvocationTargetException ? failure.getCause() : failure;
                if (cause instanceof VirtualMachineError fatal) throw fatal;
                if (cause instanceof ThreadDeath fatal) throw fatal;
                write(directory, run, action, "failed", cause);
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

    private static void write(Path directory, UUID run, String action, String result, Throwable failure) {
        String error = failure == null ? "" : failure.getClass().getName();
        String data = "{\"run\":\"" + run + "\",\"action\":\"" + action + "\",\"result\":\"" + result
                + "\",\"error_class\":\"" + error + "\",\"scope\":\"native Minecraft QA callback; no input simulation or authentication changes\"}\n";
        try {
            Files.writeString(directory.resolve(run + ".json"), data, StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE);
        } catch (IOException persistenceFailure) {
            System.err.println("PSA_QA_CONTROL FAILED run=" + run + " result=" + result + " error=" + persistenceFailure);
        }
    }
}
