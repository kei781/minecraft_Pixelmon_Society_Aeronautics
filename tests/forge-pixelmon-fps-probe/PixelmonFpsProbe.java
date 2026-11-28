package dev.psa.pixelmonfpsprobe;

import com.pixelmonmod.pixelmon.client.models.smd.AnimationType;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.UUID;
import net.irisshaders.iris.shadows.ShadowRenderingState;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.client.event.RenderLivingEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLPaths;

/** Disposable client-only observer. It never changes an entity, renderer, or input. */
@Mod("psapixelmonfpsprobe")
@Mod.EventBusSubscriber(modid = "psapixelmonfpsprobe", value = Dist.CLIENT)
public final class PixelmonFpsProbe {
    private static final UUID RUN = UUID.randomUUID();
    private static final ArrayDeque<Boolean> WALK_CONTEXT = new ArrayDeque<>();
    private static final ArrayList<Double> FRAME_MS = new ArrayList<>();
    private static long firstFrame, lastFrame, lastWrite;
    private static int walkLayers, walkSetup, walkReset, idleLayers, idleSetup;
    private static int pokemonMain, pokemonShadow, otherMain, otherShadow;
    private static int groundZero, groundPositive, battleWalkLayers;
    private static int screenshots;

    private PixelmonFpsProbe() {}

    private static boolean enabled() {
        return Boolean.getBoolean("psa.pixelmonFpsProbe")
                && Files.isRegularFile(FMLPaths.GAMEDIR.get().resolve(".psa-disposable-qa"));
    }

    public static void layerBegin(AbstractClientEntity entity) {
        if (!enabled()) return;
        boolean walk = entity instanceof PixelmonEntity
                && entity.getCurrentAnimation() == AnimationType.WALK;
        WALK_CONTEXT.push(walk);
        if (walk) {
            walkLayers++;
            if (((PixelmonEntity) entity).battleController != null) battleWalkLayers++;
        } else if (entity instanceof PixelmonEntity
                && entity.getCurrentAnimation() == AnimationType.IDLE) idleLayers++;
    }

    public static void layerEnd() {
        if (enabled()) WALK_CONTEXT.pop();
    }

    public static void setup(AbstractClientEntity entity) {
        if (!enabled() || WALK_CONTEXT.isEmpty() || !(entity instanceof PixelmonEntity)) return;
        if (WALK_CONTEXT.peek()) walkSetup++;
        else if (entity.getCurrentAnimation() == AnimationType.IDLE) idleSetup++;
    }

    public static void reset() {
        if (enabled() && !WALK_CONTEXT.isEmpty() && WALK_CONTEXT.peek()) walkReset++;
    }

    public static void radius(AbstractClientEntity entity, float value) {
        if (!enabled() || !(entity instanceof PixelmonEntity)
                || ShadowRenderingState.areShadowsCurrentlyBeingRendered()) return;
        if (value == 0.0f) groundZero++;
        else if (value > 0.0f) groundPositive++;
    }

    @SubscribeEvent
    public static void living(RenderLivingEvent.Pre<?, ?> event) {
        if (!enabled()) return;
        boolean shadow = ShadowRenderingState.areShadowsCurrentlyBeingRendered();
        if (event.getEntity() instanceof PixelmonEntity) {
            if (shadow) pokemonShadow++;
            else pokemonMain++;
        } else {
            if (shadow) otherShadow++;
            else otherMain++;
        }
    }

    @SubscribeEvent
    public static void frame(TickEvent.RenderTickEvent event) {
        if (event.phase != TickEvent.Phase.END || !enabled()) return;
        Minecraft client = Minecraft.m_91087_();
        if (client.f_91073_ == null || client.f_91074_ == null) return;
        long now = System.nanoTime();
        if (firstFrame == 0) firstFrame = now;
        if (lastFrame != 0 && FRAME_MS.size() < 3600) FRAME_MS.add((now - lastFrame) / 1_000_000.0);
        lastFrame = now;
        if (now - lastWrite >= 10_000_000_000L) {
            lastWrite = now;
            persist(now);
        }
        if (screenshots == 0 && now - firstFrame >= 40_000_000_000L && pokemonMain > 0) {
            screenshots++;
            Screenshot.m_92295_(FMLPaths.GAMEDIR.get().toFile(),
                    "psa-fps-qa-" + RUN + ".png", client.m_91385_(), ignored -> {});
        }
    }

    private static void persist(long now) {
        try {
            Path folder = FMLPaths.GAMEDIR.get().resolve("psa-validation");
            Files.createDirectories(folder);
            var sorted = new ArrayList<>(FRAME_MS);
            Collections.sort(sorted);
            String data = "{\"run\":\"" + RUN + "\",\"seconds\":" + (now - firstFrame) / 1e9
                    + ",\"frames\":" + sorted.size() + ",\"p50_ms\":" + percentile(sorted, .50)
                    + ",\"p95_ms\":" + percentile(sorted, .95) + ",\"p99_ms\":" + percentile(sorted, .99)
                    + ",\"walk_layers\":" + walkLayers + ",\"walk_setup\":" + walkSetup
                    + ",\"walk_reset\":" + walkReset + ",\"battle_walk_layers\":" + battleWalkLayers
                    + ",\"idle_layers\":" + idleLayers + ",\"idle_setup\":" + idleSetup
                    + ",\"pokemon_main\":" + pokemonMain + ",\"pokemon_shadow\":" + pokemonShadow
                    + ",\"other_main\":" + otherMain + ",\"other_shadow\":" + otherShadow
                    + ",\"ground_zero\":" + groundZero + ",\"ground_positive\":" + groundPositive
                    + ",\"screenshots_requested\":" + screenshots + "}\n";
            Path result = folder.resolve("pixelmon-fps-" + RUN + ".json");
            Path temporary = Files.createTempFile(folder, "pixelmon-fps-", ".tmp");
            try {
                Files.writeString(temporary, data);
                Files.move(temporary, result, StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.ATOMIC_MOVE);
            } finally { Files.deleteIfExists(temporary); }
        } catch (Exception error) {
            System.err.println("PSA_FPS_PROBE_WRITE_FAILED " + error.getClass().getName());
        }
    }

    private static double percentile(ArrayList<Double> sorted, double fraction) {
        return sorted.isEmpty() ? 0 : sorted.get((int) Math.ceil(sorted.size() * fraction) - 1);
    }
}
