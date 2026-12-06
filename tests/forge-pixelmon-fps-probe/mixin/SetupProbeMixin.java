package dev.psa.pixelmonfpsprobe.mixin;

import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import dev.psa.pixelmonfpsprobe.PixelmonFpsProbe;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(targets = "com.pixelmonmod.pixelmon.client.models.PixelmonModelSmd", remap = false)
public abstract class SetupProbeMixin {
    @Inject(method = "setupForRender(Lcom/pixelmonmod/pixelmon/entities/pixelmon/AbstractClientEntity;)V",
            at = @At("HEAD"), require = 1)
    private void psa$setup(AbstractClientEntity entity, CallbackInfo info) {
        PixelmonFpsProbe.setup(entity);
    }
}
