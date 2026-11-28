package dev.psa.pixelmonfpsprobe.mixin;

import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.psa.pixelmonfpsprobe.PixelmonFpsProbe;
import net.minecraft.client.renderer.MultiBufferSource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(targets = "com.pixelmonmod.pixelmon.client.render.entity.layers.PokemonShimLayer", remap = false)
public abstract class LayerProbeMixin {
    @Inject(method = "renderPixelmon(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFFFFFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;IZI)V",
            at = @At("HEAD"), require = 1)
    private void psa$begin(AbstractClientEntity entity, float a, float b, float c, float d, float e,
            float f, PoseStack pose, MultiBufferSource buffers, int light, boolean flag, int overlay,
            CallbackInfo info) {
        PixelmonFpsProbe.layerBegin(entity);
    }

    @Inject(method = "renderPixelmon(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFFFFFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;IZI)V",
            at = @At("RETURN"), require = 1)
    private void psa$end(AbstractClientEntity entity, float a, float b, float c, float d, float e,
            float f, PoseStack pose, MultiBufferSource buffers, int light, boolean flag, int overlay,
            CallbackInfo info) {
        PixelmonFpsProbe.layerEnd();
    }
}
