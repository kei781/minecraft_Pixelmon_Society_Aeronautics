package dev.psa.itemlock.mixin;

import dev.psa.itemlock.ItemLock;
import net.minecraft.server.level.ServerPlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Optional TrashSlot cursor deletion, before either a full or single extraction. */
@Pseudo
@Mixin(targets = "net.blay09.mods.trashslot.network.MessageTrashSlotClick", remap = false)
public abstract class TrashCursorMixin {
    @Inject(method = "handle", at = @At("HEAD"), cancellable = true, remap = false)
    private static void psa$keepLocked(ServerPlayer player, @Coerce Object message, CallbackInfo callback) {
        if (ItemLock.isLocked(player.containerMenu.getCarried())) {
            callback.cancel();
            ItemLock.denied(player);
            ItemLock.syncTrashSlot(player);
        }
    }
}
