package dev.psa.emptypause.mixin;

import dev.psa.emptypause.EmptyPauseMod;
import java.util.function.BooleanSupplier;
import net.minecraft.Util;
import net.minecraft.network.protocol.status.ServerStatus;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.dedicated.DedicatedServer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.gen.Invoker;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Keep transport and console alive without advancing any gameplay tick. */
@Mixin(value = MinecraftServer.class, remap = false)
public abstract class MinecraftServerPauseMixin {
    @Shadow private long f_129724_;
    @Shadow private ServerStatus f_129757_;
    @Invoker("m_271988_") protected abstract ServerStatus psa$buildServerStatus();
    @Invoker("resetStatusCache") protected abstract void psa$resetForgeStatusCache(ServerStatus status);

    @Unique private boolean psa$hadOnlinePlayer;
    @Unique private boolean psa$loggedInitialPause;

    @Inject(method = "m_5705_", at = @At("HEAD"), cancellable = true)
    private void psa$pauseWhenEmpty(BooleanSupplier haveTime, CallbackInfo info) {
        MinecraftServer server = (MinecraftServer) (Object) this;
        if (!(server instanceof DedicatedServer dedicated)) {
            return;
        }
        if (server.m_6846_().m_11309_() != 0) {
            if (!psa$hadOnlinePlayer) {
                EmptyPauseMod.LOGGER.info("PSA empty pause: resumed with an online player");
            }
            psa$hadOnlinePlayer = true;
            return;
        }

        boolean enteredPause = false;
        if (psa$hadOnlinePlayer) {
            // Normal autosaves and chunk-unload saves stop during the pause.
            // Flush at this edge so recently dirty chunks bypass their save
            // cooldown and queued writes finish before gameplay is suspended.
            if (!server.m_195514_(true, true, false)) {
                // Vanilla returns false when it iterated no levels. Exceptions
                // from the actual save are deliberately allowed to propagate.
                EmptyPauseMod.LOGGER.error("PSA empty pause: saveEverything found no levels");
            }
            psa$hadOnlinePlayer = false;
            enteredPause = true;
            EmptyPauseMod.LOGGER.info("PSA empty pause: last player left; save requested and simulation paused");
        } else if (!psa$loggedInitialPause) {
            psa$loggedInitialPause = true;
            enteredPause = true;
            EmptyPauseMod.LOGGER.info("PSA empty pause: no players online; simulation paused");
        }

        // Forge serves a pre-encoded cached status JSON. Refresh both its
        // native status object and that JSON even though gameplay is paused.
        long now = Util.m_137569_();
        if (enteredPause || now - f_129724_ >= 5_000_000_000L) {
            f_129724_ = now;
            f_129757_ = psa$buildServerStatus();
            psa$resetForgeStatusCache(f_129757_);
        }

        // MinecraftServer.tickChildren normally performs these after all level ticks.
        // The outer run loop still drains queued tasks and advances its real-time
        // scheduling deadline, so authentication can finish without catch-up ticks.
        server.m_129919_().m_9721_();
        server.m_6846_().m_11288_();
        dedicated.m_139665_();
        info.cancel();
    }
}
