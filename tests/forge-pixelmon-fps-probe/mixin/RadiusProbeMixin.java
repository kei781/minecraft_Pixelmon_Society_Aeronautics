package dev.psa.pixelmonfpsprobe.mixin;

import com.pixelmonmod.pixelmon.client.models.PixelmonModelBase;
import com.pixelmonmod.pixelmon.client.render.entity.renderers.AbstractPokemonRenderer;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.psa.pixelmonfpsprobe.PixelmonFpsProbe;
import net.minecraft.client.renderer.MultiBufferSource;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(value = AbstractPokemonRenderer.class, remap = false, priority = 500)
public abstract class RadiusProbeMixin extends MobRenderer<AbstractClientEntity, PixelmonModelBase<AbstractClientEntity>> {
    protected RadiusProbeMixin(EntityRendererProvider.Context context,
            PixelmonModelBase<AbstractClientEntity> model, float radius) {
        super(context, model, radius);
    }

    @Inject(method = "render(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;I)V",
            at = @At("RETURN"), require = 1)
    private void psa$radius(AbstractClientEntity entity, float yaw, float partialTick,
            PoseStack pose, MultiBufferSource buffers, int light, CallbackInfo info) {
        PixelmonFpsProbe.radius(entity, this.f_114477_);
    }
}
