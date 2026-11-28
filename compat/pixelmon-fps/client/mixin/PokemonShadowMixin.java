package dev.psa.pixelmonfps.client.mixin;

import com.pixelmonmod.pixelmon.client.models.PixelmonModelBase;
import com.pixelmonmod.pixelmon.client.render.entity.renderers.AbstractPokemonRenderer;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.psa.pixelmonfps.client.PixelmonFieldVisuals;
import dev.psa.pixelmonfps.client.FieldVisualOptions;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.MultiBufferSource;
import net.irisshaders.iris.shadows.ShadowRenderingState;
import org.objectweb.asm.Opcodes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(value = AbstractPokemonRenderer.class, remap = false)
public abstract class PokemonShadowMixin extends MobRenderer<AbstractClientEntity, PixelmonModelBase<AbstractClientEntity>> {
    @Unique private boolean psa$hidePokemonShadow;

    protected PokemonShadowMixin(EntityRendererProvider.Context context,
            PixelmonModelBase<AbstractClientEntity> model, float radius) {
        super(context, model, radius);
    }

    @Inject(method = "render(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;I)V",
            at = @At("HEAD"), cancellable = true, require = 1, allow = 1)
    private void psa$skipPokemonShaderShadow(AbstractClientEntity entity, float yaw, float partialTick,
            PoseStack pose, MultiBufferSource buffers, int light, CallbackInfo info) {
        this.psa$hidePokemonShadow = entity instanceof PixelmonEntity
                && !PixelmonFieldVisuals.battleVisuals(entity)
                && !FieldVisualOptions.shadowsInField();
        if (this.psa$hidePokemonShadow && ShadowRenderingState.areShadowsCurrentlyBeingRendered()) {
            this.f_114477_ = 0.0f;
            info.cancel();
        }
    }

    @Redirect(method = "render(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;FFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;I)V",
            at = @At(value = "FIELD", target = "Lcom/pixelmonmod/pixelmon/client/render/entity/renderers/AbstractPokemonRenderer;f_114477_:F",
                    opcode = Opcodes.PUTFIELD), require = 2, allow = 2)
    private void psa$removeGroundShadow(AbstractPokemonRenderer<?> renderer, float radius) {
        this.f_114477_ = this.psa$hidePokemonShadow ? 0.0f : radius;
    }
}
