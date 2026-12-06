package dev.psa.itemlock.mixin;

import dev.psa.itemlock.ItemLock;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.common.util.FakePlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(ServerPlayer.class)
public abstract class SelectedDropMixin {
    @Inject(method = "m_182294_(Z)Z", at = @At("HEAD"), cancellable = true, remap = false)
    private void psa$beforeExtraction(boolean wholeStack, CallbackInfoReturnable<Boolean> callback) {
        ServerPlayer player = (ServerPlayer) (Object) this;
        if (!(player instanceof FakePlayer) && ItemLock.isLocked(player.getMainHandItem())) {
            ItemLock.denied(player);
            callback.setReturnValue(false);
        }
    }
}
