package dev.psa.itemlock.mixin;

import dev.psa.itemlock.ItemLock;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Optional TrashSlot 15.1.3 deletion key, including each bulk-delete candidate. */
@Pseudo
@Mixin(targets = "net.blay09.mods.trashslot.network.MessageDeleteFromSlot", remap = false)
public abstract class TrashDeleteMixin {
    @Inject(method = "attemptDeleteFromSlot", at = @At("HEAD"), cancellable = true, remap = false)
    private static void psa$keepLocked(Player player, AbstractContainerMenu menu, int slot,
                                      CallbackInfoReturnable<Boolean> callback) {
        if (player instanceof ServerPlayer serverPlayer && slot >= 0 && slot < menu.slots.size()
                && ItemLock.isLocked(menu.getSlot(slot).getItem())) {
            ItemLock.denied(serverPlayer);
            callback.setReturnValue(false);
        }
    }
}
