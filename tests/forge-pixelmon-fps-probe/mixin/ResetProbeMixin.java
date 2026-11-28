package dev.psa.pixelmonfpsprobe.mixin;

import com.pixelmonmod.pixelmon.client.models.smd.SmdModel;
import dev.psa.pixelmonfpsprobe.PixelmonFpsProbe;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(targets = "com.pixelmonmod.pixelmon.client.models.smd.ValveStudioModel", remap = false)
public abstract class ResetProbeMixin {
    @Inject(method = "resetVerts(Lcom/pixelmonmod/pixelmon/client/models/smd/SmdModel;)V",
            at = @At("HEAD"), require = 1)
    private void psa$reset(SmdModel model, CallbackInfo info) {
        PixelmonFpsProbe.reset();
    }
}
