package dev.psa.pixelmonfps.client.mixin;

import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import dev.psa.pixelmonfps.client.FieldVisualOptions;
import dev.psa.pixelmonfps.client.PixelmonFieldVisuals;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(targets = "com.pixelmonmod.pixelmon.client.render.entity.layers.PokemonShimLayer", remap = false)
public abstract class FieldAnimationMixin {
    @Redirect(method = "renderPixelmon(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFFFFFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;IZI)V",
            at = @At(value = "INVOKE",
                    target = "Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;isAnimated()Z"),
            require = 1, allow = 1)
    private boolean psa$animateOnlyInBattle(AbstractClientEntity entity) {
        if (entity instanceof PixelmonEntity && !PixelmonFieldVisuals.battleVisuals(entity)
                && !FieldVisualOptions.animateInField()) {
            // Pixelmon's own disabled-animation branch restores bind-pose
            // vertices and skips setupForRender/updateAnimation/animate.
            return false;
        }
        return entity.isAnimated();
    }
}
