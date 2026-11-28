package dev.psa.pixelmonfpsprobe;

import com.google.gson.JsonObject;
import com.google.gson.JsonArray;
import com.pixelmonmod.pixelmon.client.ClientProxy;
import com.pixelmonmod.pixelmon.client.models.smd.AnimationType;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.lang.reflect.Method;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HexFormat;
import java.util.Set;
import java.util.UUID;
import net.irisshaders.iris.api.v0.IrisApi;
import net.irisshaders.iris.shadows.ShadowRenderingState;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.client.event.RenderLivingEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.ModList;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLPaths;

/** Disposable client observer. Never changes an entity, renderer, or input. */
@Mod("psapixelmonfpsprobe")
@Mod.EventBusSubscriber(modid = "psapixelmonfpsprobe", value = Dist.CLIENT)
public final class PixelmonFpsProbe {
    private static final Path ROOT = FMLPaths.GAMEDIR.get();
    // Checked once: per-render filesystem stats would bias the A/B timings and
    // changing the marker mid-render could unbalance CONTEXT.
    private static final boolean ENABLED = Boolean.getBoolean("psa.pixelmonFpsProbe")
            && Files.isRegularFile(ROOT.resolve(".psa-disposable-qa"));
    private static final UUID RUN = UUID.randomUUID();
    private static final Path SCREENSHOT = ROOT.resolve("screenshots/psa-fps-qa-" + RUN + ".png");
    private static final ArrayDeque<Context> CONTEXT = new ArrayDeque<>();
    private static final ArrayList<Double> FRAME_MS = new ArrayList<>();
    private static final long WARMUP_NS = 30_000_000_000L;
    private static final boolean FUNCTIONAL = Boolean.getBoolean("psa.pixelmonFpsProbe.functional");
    private static final long SAMPLE_NS = FUNCTIONAL ? 600_000_000_000L : 60_000_000_000L;
    private static final int MAX_OPTION_SEGMENTS = 16;
    private static final int MAX_PHASE_TRANSITIONS = 64;
    private static final Path FIELD_CONFIG = FMLPaths.CONFIGDIR.get()
            .resolve("psa-pixelmon-field-visuals.properties");
    private static final Set<String> OPTION_KEYS = Set.of("renderDistance", "simulationDistance",
            "entityShadows", "fullscreen", "fullscreenResolution", "graphicsMode", "maxFps");
    private record Context(boolean field, boolean localBattle, boolean spectating,
                           boolean entityBattle, boolean walk, boolean idle,
                           boolean shadow, boolean worldRender) {
        boolean battle() { return localBattle || spectating || entityBattle; }
        int bucket() { return field ? (shadow ? 1 : 0) : battle() ? (shadow ? 3 : 2) : -1; }
    }

    private static long worldStart, sampleStart, sampleEnd, lastFrame, lastWrite;
    private static long frameIndex, lastFieldFrame = -1000;
    private static boolean measuring, completed, interrupted, screenshotRequested, screenshotSaved;
    private static boolean intervalsTruncated;
    private static boolean screenshotCallback, sawFieldMain, sawBattleMain, sawEntityBattle;
    private static boolean sawFieldPhase, sawBattleAfterField, fieldBattleFieldObserved;
    private static boolean phaseTransitionsTruncated;
    private static boolean addonLoaded, shaderStart, shaderEnd;
    private static String addonSha, probeSha, optionsSha, oculusSha, addonFile, probeFile;
    private static String worldStartedUtc, sampleStartedUtc, sampleEndedUtc, lastPhase;
    private static String screenshotMessage = "not_requested", screenshotSha = "missing";
    private static String fieldConfigShaAtWorldStart, fieldConfigShaAtEnd;
    private static String optionReadError = "none", initialOptionState, segmentConfigSha, segmentStartedUtc;
    private static boolean segmentShaderAtStart;
    private static Method animationGetter, shadowGetter;
    private static int currentOptionState = -1, completedOptionSegments;
    private static boolean optionSegmentsTruncated;
    private static long segmentStart;
    private static int[] segmentLayers, segmentSetups, segmentResets, segmentRendererReturns;
    private static int[] segmentGroundZero, segmentGroundPositive;
    private static int segmentFrames, segmentFieldFrames, segmentBattleFrames;
    private static int segmentLocalBattleFrames, segmentSpectatingFrames, segmentEntityBattleFrames;
    private static final JsonArray optionSegments = new JsonArray();
    private static JsonObject options = new JsonObject();
    private static final JsonArray phaseTransitions = new JsonArray();
    // Buckets: field main, field shadow, battle main, battle shadow.
    private static final int[] layers = new int[4], setups = new int[4], resets = new int[4];
    private static final int[] rendererReturns = new int[4], groundZero = new int[4], groundPositive = new int[4];
    private static int frameCount, excludedAfterWrite, fieldRenderFrames, battleRenderFrames;
    private static int fieldWalkMain, fieldIdleMain, fieldOtherMain;
    private static int localBattleFrames, spectatingFrames, entityBattleFrames;
    private static int localBattleLayersMain, spectatingLayersMain, entityBattleLayersMain;
    private static int pokemonMain, pokemonShadow, otherMain, otherShadow, contextUnderflow;
    private static int worldPassDepth, worldPassUnderflow, worldPassLeakedAtFrameEnd;
    private static int windowWidth, windowHeight;

    // Forge constructs the @Mod class reflectively; it requires public access.
    public PixelmonFpsProbe() {}

    private static boolean activeWorld() {
        Minecraft client = Minecraft.m_91087_();
        return client.f_91073_ != null && client.f_91074_ != null;
    }

    private static boolean worldRender() {
        // The battle UI itself extends Screen, while GameRenderer still draws
        // the world behind it. The LevelRenderer mixin marks only that pass;
        // inventory/summary preview models remain outside it.
        return activeWorld() && worldPassDepth > 0;
    }

    public static void worldPassBegin() {
        if (!ENABLED) return;
        // Once per outer world pass. The getters are live volatile options;
        // reading them here attributes the following render to the right state.
        if (FUNCTIONAL && measuring && worldPassDepth == 0)
            observeOptionState(System.nanoTime());
        worldPassDepth++;
    }

    public static void worldPassEnd() {
        if (!ENABLED) return;
        if (worldPassDepth == 0) worldPassUnderflow++;
        else worldPassDepth--;
    }

    private static boolean localBattle() {
        return ClientProxy.battleManager != null && ClientProxy.battleManager.isBattling();
    }

    private static boolean spectating() {
        return ClientProxy.battleManager != null && ClientProxy.battleManager.isSpectating;
    }

    private static Context classify(AbstractClientEntity entity, boolean shadow, boolean inWorld) {
        boolean pokemon = entity instanceof PixelmonEntity;
        boolean local = pokemon && localBattle();
        boolean watching = pokemon && spectating();
        boolean entityBattle = pokemon && ((PixelmonEntity) entity).battleController != null;
        AnimationType animation = pokemon ? entity.getCurrentAnimation() : null;
        return new Context(pokemon && !local && !watching && !entityBattle,
                local, watching, entityBattle, animation == AnimationType.WALK,
                animation == AnimationType.IDLE, shadow, inWorld);
    }

    public static void layerBegin(AbstractClientEntity entity) {
        if (!ENABLED) return;
        Context context = classify(entity, ShadowRenderingState.areShadowsCurrentlyBeingRendered(),
                worldRender());
        CONTEXT.push(context);
        if (!context.worldRender()) return;
        if (context.field() && !context.shadow()) {
            lastFieldFrame = frameIndex;
            sawFieldMain = true;
        }
        if (context.battle() && !context.shadow()) sawBattleMain = true;
        if (context.entityBattle()) sawEntityBattle = true;
        if (!measuring) return;
        int bucket = context.bucket();
        if (bucket >= 0) layers[bucket]++;
        if (context.shadow()) return;
        if (context.field()) {
            if (context.walk()) fieldWalkMain++;
            else if (context.idle()) fieldIdleMain++;
            else fieldOtherMain++;
        } else if (context.battle()) {
            if (context.localBattle()) localBattleLayersMain++;
            if (context.spectating()) spectatingLayersMain++;
            if (context.entityBattle()) entityBattleLayersMain++;
        }
    }

    public static void layerEnd() {
        if (!ENABLED) return;
        if (CONTEXT.isEmpty()) { contextUnderflow++; return; }
        CONTEXT.pop();
    }

    public static void setup(AbstractClientEntity entity) {
        if (!ENABLED || !measuring || CONTEXT.isEmpty() || !(entity instanceof PixelmonEntity)) return;
        Context c = CONTEXT.peek();
        if (c.worldRender() && c.bucket() >= 0) setups[c.bucket()]++;
    }

    public static void reset() {
        if (!ENABLED || !measuring || CONTEXT.isEmpty()) return;
        Context c = CONTEXT.peek();
        if (c.worldRender() && c.bucket() >= 0) resets[c.bucket()]++;
    }

    public static void radius(AbstractClientEntity entity, float value) {
        if (!ENABLED || !measuring || !worldRender() || !(entity instanceof PixelmonEntity)) return;
        Context c = classify(entity, ShadowRenderingState.areShadowsCurrentlyBeingRendered(), true);
        if (c.bucket() < 0) return;
        rendererReturns[c.bucket()]++;
        if (value == 0.0f) groundZero[c.bucket()]++;
        else if (value > 0.0f) groundPositive[c.bucket()]++;
    }

    @SubscribeEvent
    public static void living(RenderLivingEvent.Pre<?, ?> event) {
        if (!ENABLED || !measuring || !worldRender()) return;
        boolean shadow = ShadowRenderingState.areShadowsCurrentlyBeingRendered();
        if (event.getEntity() instanceof PixelmonEntity) {
            if (shadow) pokemonShadow++; else pokemonMain++;
        } else {
            if (shadow) otherShadow++; else otherMain++;
        }
    }

    @SubscribeEvent
    public static void frame(TickEvent.RenderTickEvent event) {
        if (!ENABLED || interrupted || event.phase != TickEvent.Phase.END) return;
        long now = System.nanoTime();
        if (!activeWorld()) {
            if (worldStart != 0 && !completed) {
                interrupted = true;
                measuring = false;
                if (FUNCTIONAL) closeOptionSegment(now);
                fieldConfigShaAtEnd = sha(FIELD_CONFIG);
                persist("interrupted", now);
            }
            lastFrame = 0;
            clearFrameObservations();
            return;
        }
        if (worldPassDepth != 0) {
            worldPassLeakedAtFrameEnd++;
            worldPassDepth = 0;
        }
        frameIndex++;
        if (worldStart == 0) {
            worldStart = now;
            collectRunConditions();
            persist("warming", now);
        }
        if (!measuring && !completed && now - worldStart >= WARMUP_NS) {
            measuring = true; sampleStart = now; sampleEnd = now + SAMPLE_NS;
            sampleStartedUtc = Instant.now().toString();
            shaderStart = IrisApi.getInstance().isShaderPackInUse();
            lastFrame = 0; lastWrite = now;
            clearFrameObservations();
            return; // The warm-up frame is outside the measurement window.
        }
        if (measuring) {
            if (localBattle()) localBattleFrames++;
            if (spectating()) spectatingFrames++;
            if (sawEntityBattle) entityBattleFrames++;
            if (sawFieldMain) fieldRenderFrames++;
            if (sawBattleMain) battleRenderFrames++;
            recordPhase(spectating() ? "spectating" : localBattle() ? "local_battle"
                    : sawEntityBattle ? "entity_battle" : sawFieldMain ? "field" : "no_pokemon", now);
            if (!FUNCTIONAL && lastFrame != 0) {
                if (FRAME_MS.size() < 30000) FRAME_MS.add((now - lastFrame) / 1_000_000.0);
                else intervalsTruncated = true;
            }
            frameCount++; lastFrame = now;
            if (now - lastWrite >= 10_000_000_000L) {
                lastWrite = now; persist("recording", now);
                lastFrame = 0; // Exclude the JSON write from frame-time intervals.
                excludedAfterWrite++;
            }
            if (now >= sampleEnd) {
                measuring = false; completed = true;
                sampleEndedUtc = Instant.now().toString();
                shaderEnd = IrisApi.getInstance().isShaderPackInUse();
                if (FUNCTIONAL) closeOptionSegment(now);
                fieldConfigShaAtEnd = sha(FIELD_CONFIG);
                persist("complete", now);
            }
        }
        clearFrameObservations();
        // Screenshot evidence needs a field Pokemon rendered in the recent
        // main world pass; a cumulative hit or GUI model is insufficient.
        if ((completed || (FUNCTIONAL && measuring && now - sampleStart >= 40_000_000_000L))
                && !screenshotRequested && Minecraft.m_91087_().f_91080_ == null
                && frameIndex - lastFieldFrame <= 2) {
            screenshotRequested = true;
            try {
                Screenshot.m_92295_(ROOT.toFile(), SCREENSHOT.getFileName().toString(),
                        Minecraft.m_91087_().m_91385_(), message -> {
                            screenshotCallback = true;
                            screenshotMessage = message.getString();
                            try { screenshotSaved = Files.isRegularFile(SCREENSHOT)
                                    && Files.size(SCREENSHOT) > 0; }
                            catch (Exception failure) { screenshotMessage += " / " + failure; }
                            if (screenshotSaved) screenshotSha = sha(SCREENSHOT);
                            persist(completed ? "complete" : "recording", System.nanoTime());
                        });
            } catch (Exception failure) {
                screenshotMessage = "request_error:" + failure.getClass().getSimpleName();
                persist(completed ? "complete" : "recording", System.nanoTime());
            }
        }
    }

    private static void clearFrameObservations() {
        sawFieldMain = false;
        sawBattleMain = false;
        sawEntityBattle = false;
    }

    private static void recordPhase(String phase, long now) {
        if (phase.equals(lastPhase)) return;
        JsonObject entry = new JsonObject();
        entry.addProperty("seconds_from_sample_start", (now - sampleStart) / 1e9);
        entry.addProperty("state", phase);
        if (phaseTransitions.size() < MAX_PHASE_TRANSITIONS) phaseTransitions.add(entry);
        else phaseTransitionsTruncated = true;
        if (phase.equals("field")) {
            if (sawBattleAfterField) fieldBattleFieldObserved = true;
            sawFieldPhase = true;
        } else if (!phase.equals("no_pokemon") && sawFieldPhase) sawBattleAfterField = true;
        lastPhase = phase;
    }

    private static void bindOptionGetters() {
        if (!addonLoaded) return; // The baseline deliberately has no optional add-on class.
        try {
            Class<?> type = Class.forName("dev.psa.pixelmonfps.client.FieldVisualOptions", false,
                    PixelmonFpsProbe.class.getClassLoader());
            animationGetter = type.getMethod("animateInField");
            shadowGetter = type.getMethod("shadowsInField");
        } catch (ReflectiveOperationException | LinkageError | SecurityException failure) {
            optionReadError = "bind:" + failure.getClass().getSimpleName();
        }
    }

    private static int readOptionState() {
        int state = 4; // Baseline without add-on, or an explicitly reported read failure.
        if (addonLoaded && animationGetter != null && shadowGetter != null) {
            try {
                boolean animation = (Boolean) animationGetter.invoke(null);
                boolean shadows = (Boolean) shadowGetter.invoke(null);
                state = (animation ? 1 : 0) | (shadows ? 2 : 0);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError failure) {
                optionReadError = "invoke:" + failure.getClass().getSimpleName();
                animationGetter = null;
                shadowGetter = null;
            }
        }
        return state;
    }

    private static void observeOptionState(long now) {
        int state = readOptionState();
        if (state == currentOptionState) return;
        if (currentOptionState >= 0) closeOptionSegment(now);
        currentOptionState = state;
        if (completedOptionSegments >= MAX_OPTION_SEGMENTS) {
            optionSegmentsTruncated = true;
            return;
        }
        segmentStart = now;
        segmentStartedUtc = Instant.now().toString();
        segmentShaderAtStart = IrisApi.getInstance().isShaderPackInUse();
        // FieldVisualSettings atomically saves before updating the volatile
        // getters, so this hash identifies the committed setting at transition.
        segmentConfigSha = sha(FIELD_CONFIG);
        segmentLayers = layers.clone();
        segmentSetups = setups.clone();
        segmentResets = resets.clone();
        segmentRendererReturns = rendererReturns.clone();
        segmentGroundZero = groundZero.clone();
        segmentGroundPositive = groundPositive.clone();
        segmentFrames = frameCount;
        segmentFieldFrames = fieldRenderFrames;
        segmentBattleFrames = battleRenderFrames;
        segmentLocalBattleFrames = localBattleFrames;
        segmentSpectatingFrames = spectatingFrames;
        segmentEntityBattleFrames = entityBattleFrames;
    }

    private static String optionStateLabel(int state) {
        return switch (state) {
            case 0 -> "off_off";
            case 1 -> "on_off";
            case 2 -> "off_on";
            case 3 -> "on_on";
            default -> addonLoaded ? "unreadable" : "baseline_without_addon";
        };
    }

    private static JsonObject optionSegmentSnapshot(long now, boolean closed) {
        JsonObject result = new JsonObject();
        result.addProperty("state", optionStateLabel(currentOptionState));
        if (currentOptionState < 4) {
            result.addProperty("animate_in_field", (currentOptionState & 1) != 0);
            result.addProperty("shadows_in_field", (currentOptionState & 2) != 0);
        }
        result.addProperty("start_seconds", (segmentStart - sampleStart) / 1e9);
        result.addProperty("end_seconds", (now - sampleStart) / 1e9);
        result.addProperty("started_at_utc", segmentStartedUtc);
        if (closed) result.addProperty("ended_at_utc", Instant.now().toString());
        result.addProperty("closed", closed);
        result.addProperty("config_sha256_at_start", segmentConfigSha);
        if (closed) result.addProperty("config_sha256_at_end", sha(FIELD_CONFIG));
        result.addProperty("shader_at_start", segmentShaderAtStart);
        if (closed) result.addProperty("shader_at_end", IrisApi.getInstance().isShaderPackInUse());
        result.addProperty("frames", frameCount - segmentFrames);
        result.addProperty("field_render_frames", fieldRenderFrames - segmentFieldFrames);
        result.addProperty("battle_render_frames", battleRenderFrames - segmentBattleFrames);
        result.addProperty("local_battle_frames", localBattleFrames - segmentLocalBattleFrames);
        result.addProperty("spectating_frames", spectatingFrames - segmentSpectatingFrames);
        result.addProperty("entity_battle_frames", entityBattleFrames - segmentEntityBattleFrames);
        for (int i = 0; i < 4; i++) {
            JsonObject pass = new JsonObject();
            pass.addProperty("layers", layers[i] - segmentLayers[i]);
            pass.addProperty("setup", setups[i] - segmentSetups[i]);
            pass.addProperty("reset", resets[i] - segmentResets[i]);
            pass.addProperty("renderer_returns", rendererReturns[i] - segmentRendererReturns[i]);
            pass.addProperty("ground_radius_zero", groundZero[i] - segmentGroundZero[i]);
            pass.addProperty("ground_radius_positive", groundPositive[i] - segmentGroundPositive[i]);
            result.add(new String[] {"field_main", "field_shadow", "battle_main", "battle_shadow"}[i], pass);
        }
        return result;
    }

    private static void closeOptionSegment(long now) {
        if (currentOptionState < 0) return;
        if (completedOptionSegments < MAX_OPTION_SEGMENTS)
            optionSegments.add(optionSegmentSnapshot(now, true));
        else optionSegmentsTruncated = true;
        completedOptionSegments++;
        currentOptionState = -1;
    }

    private static Path modPath(String id) {
        var info = ModList.get().getModFileById(id);
        return info == null ? null : info.getFile().getFilePath();
    }

    private static void collectRunConditions() {
        worldStartedUtc = Instant.now().toString();
        addonLoaded = ModList.get().isLoaded("psapixelmonfieldvisuals");
        bindOptionGetters();
        initialOptionState = optionStateLabel(readOptionState());
        Path addon = modPath("psapixelmonfieldvisuals");
        Path probe = modPath("psapixelmonfpsprobe");
        addonFile = addon == null ? "missing" : addon.getFileName().toString();
        probeFile = probe == null ? "missing" : probe.getFileName().toString();
        addonSha = sha(addon);
        probeSha = sha(probe);
        optionsSha = sha(ROOT.resolve("options.txt"));
        oculusSha = sha(ROOT.resolve("config/oculus.properties"));
        fieldConfigShaAtWorldStart = sha(FIELD_CONFIG);
        Minecraft client = Minecraft.m_91087_();
        windowWidth = client.m_91268_().m_85445_();
        windowHeight = client.m_91268_().m_85446_();
        try {
            for (String line : Files.readAllLines(ROOT.resolve("options.txt"))) {
                int colon = line.indexOf(':');
                if (colon > 0 && OPTION_KEYS.contains(line.substring(0, colon)))
                    options.addProperty(line.substring(0, colon), line.substring(colon + 1));
            }
        } catch (Exception failure) {
            options.addProperty("read_error", failure.getClass().getSimpleName());
        }
    }

    private static String sha(Path path) {
        try {
            if (path == null || !Files.isRegularFile(path)) return "missing";
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(Files.readAllBytes(path)));
        } catch (Exception failure) { return "error:" + failure.getClass().getSimpleName(); }
    }

    private static void persist(String status, long now) {
        try {
            Path folder = ROOT.resolve("psa-validation"); Files.createDirectories(folder);
            var sorted = new ArrayList<>(FRAME_MS); Collections.sort(sorted);
            JsonObject result = new JsonObject();
            result.addProperty("schema", "psa-pixelmon-fps-probe-v3");
            result.addProperty("run", RUN.toString()); result.addProperty("status", status);
            result.addProperty("mode", FUNCTIONAL ? "bounded_hot_toggle_functional" : "single_state_fps");
            result.addProperty("opted_in_at_class_load", ENABLED);
            result.addProperty("world_started_at_utc", worldStartedUtc);
            result.addProperty("sample_started_at_utc", sampleStartedUtc);
            result.addProperty("sample_ended_at_utc", sampleEndedUtc);
            result.addProperty("warmup_seconds", 30);
            result.addProperty("sample_target_seconds", FUNCTIONAL ? 600 : 60);
            result.addProperty("sample_elapsed_seconds", sampleStart == 0 ? 0
                    : (Math.min(now, sampleEnd) - sampleStart) / 1e9);
            result.addProperty("sample_complete", completed);
            result.addProperty("sample_interrupted", interrupted);
            result.addProperty("frames", frameCount); result.addProperty("intervals", sorted.size());
            result.addProperty("intervals_truncated", intervalsTruncated);
            result.addProperty("intervals_excluded_after_json_write", excludedAfterWrite);
            result.addProperty("fps_metrics_comparable", !FUNCTIONAL && completed);
            if (!FUNCTIONAL) {
                result.addProperty("p50_ms", percentile(sorted, .50));
                result.addProperty("p95_ms", percentile(sorted, .95));
                result.addProperty("p99_ms", percentile(sorted, .99));
            }
            result.addProperty("addon_loaded", addonLoaded); result.addProperty("addon_file", addonFile);
            result.addProperty("addon_sha256", addonSha);
            result.addProperty("probe_file", probeFile); result.addProperty("probe_sha256", probeSha);
            result.addProperty("options_sha256", optionsSha);
            result.addProperty("oculus_config_sha256", oculusSha);
            result.addProperty("field_config_sha256_at_world_start", fieldConfigShaAtWorldStart);
            result.addProperty("field_config_sha256_at_end", fieldConfigShaAtEnd);
            result.addProperty("initial_live_option_state", initialOptionState);
            result.addProperty("window_width", windowWidth); result.addProperty("window_height", windowHeight);
            result.add("options", options);
            result.addProperty("shader_at_sample_start", shaderStart);
            result.addProperty("shader_at_sample_end", shaderEnd);
            result.addProperty("field_render_frames", fieldRenderFrames);
            result.addProperty("battle_render_frames", battleRenderFrames);
            result.addProperty("local_battle_frames", localBattleFrames);
            result.addProperty("spectating_frames", spectatingFrames);
            result.addProperty("entity_battle_frames", entityBattleFrames);
            result.addProperty("field_battle_field_observed", fieldBattleFieldObserved);
            result.add("phase_transitions", phaseTransitions);
            result.addProperty("phase_transitions_truncated", phaseTransitionsTruncated);
            result.add("field_main", bucketJson(0)); result.add("field_shadow", bucketJson(1));
            result.add("battle_main", bucketJson(2)); result.add("battle_shadow", bucketJson(3));
            result.addProperty("field_walk_main_layers", fieldWalkMain);
            result.addProperty("field_idle_main_layers", fieldIdleMain);
            result.addProperty("field_other_main_layers", fieldOtherMain);
            result.addProperty("local_battle_main_layers", localBattleLayersMain);
            result.addProperty("spectating_main_layers", spectatingLayersMain);
            result.addProperty("entity_battle_main_layers", entityBattleLayersMain);
            result.addProperty("pokemon_main", pokemonMain); result.addProperty("pokemon_shadow", pokemonShadow);
            result.addProperty("other_main", otherMain); result.addProperty("other_shadow", otherShadow);
            result.addProperty("context_underflow", contextUnderflow);
            result.addProperty("world_pass_underflow", worldPassUnderflow);
            result.addProperty("world_pass_leaked_at_frame_end", worldPassLeakedAtFrameEnd);
            if (FUNCTIONAL) {
                result.addProperty("option_read_error", optionReadError);
                result.addProperty("option_segments_truncated", optionSegmentsTruncated
                        || (currentOptionState >= 0 && completedOptionSegments >= MAX_OPTION_SEGMENTS));
                JsonArray segments = new JsonArray();
                for (var segment : optionSegments) segments.add(segment);
                if (currentOptionState >= 0 && completedOptionSegments < MAX_OPTION_SEGMENTS)
                    segments.add(optionSegmentSnapshot(now, false));
                result.add("option_segments", segments);
            }
            result.addProperty("screenshot_requested", screenshotRequested);
            result.addProperty("screenshot_callback_received", screenshotCallback);
            result.addProperty("screenshot_saved", screenshotSaved);
            result.addProperty("screenshot_file", SCREENSHOT.getFileName().toString());
            result.addProperty("screenshot_message", screenshotMessage);
            result.addProperty("screenshot_sha256", screenshotSha);
            Path target = folder.resolve("pixelmon-fps-" + RUN + ".json");
            Path temporary = Files.createTempFile(folder, "pixelmon-fps-", ".tmp");
            try {
                Files.writeString(temporary, result + "\n");
                Files.move(temporary, target, StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.ATOMIC_MOVE);
            } finally { Files.deleteIfExists(temporary); }
        } catch (Exception failure) {
            System.err.println("PSA_FPS_PROBE_WRITE_FAILED " + failure.getClass().getName());
        }
    }

    private static JsonObject bucketJson(int index) {
        JsonObject value = new JsonObject();
        value.addProperty("layers", layers[index]);
        value.addProperty("setup", setups[index]);
        value.addProperty("reset", resets[index]);
        value.addProperty("renderer_returns", rendererReturns[index]);
        value.addProperty("ground_radius_zero", groundZero[index]);
        value.addProperty("ground_radius_positive", groundPositive[index]);
        return value;
    }

    private static double percentile(ArrayList<Double> sorted, double fraction) {
        return sorted.isEmpty() ? 0 : sorted.get((int) Math.ceil(sorted.size() * fraction) - 1);
    }
}
