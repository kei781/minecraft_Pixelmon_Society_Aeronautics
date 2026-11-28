package dev.psa.pixelmonfps.client.mixin;

import com.pixelmonmod.pixelmon.client.ClientProxy;
import com.pixelmonmod.pixelmon.client.models.smd.AnimationType;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(targets = "com.pixelmonmod.pixelmon.client.render.entity.layers.PokemonShimLayer", remap = false)
public abstract class FieldWalkMixin {
    @Redirect(method = "renderPixelmon(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFFFFFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;IZI)V",
            at = @At(value = "INVOKE",
                    target = "Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;isAnimated()Z"),
            require = 1, allow = 1)
    private boolean psa$animateExceptFieldWalk(AbstractClientEntity entity) {
        if (entity instanceof PixelmonEntity pokemon && pokemon.battleController == null
                && entity.getCurrentAnimation() == AnimationType.WALK
                && (ClientProxy.battleManager == null || (!ClientProxy.battleManager.isBattling()
                        && !ClientProxy.battleManager.isSpectating))) {
            // The original false branch resets to the bind pose and skips
            // setupForRender/updateAnimation/ValveStudioModel.animate.
            return false;
        }
        return entity.isAnimated();
    }
}
