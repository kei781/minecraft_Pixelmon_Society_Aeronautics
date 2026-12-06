package dev.psa.pixelmonfps.server.mixin;

import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import net.minecraft.world.entity.Mob;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(value = Mob.class, remap = false)
public abstract class PokemonAmbientCryMixin {
    @Inject(method = "m_8032_", at = @At("HEAD"), cancellable = true)
    private void psa$throttleAmbientCry(CallbackInfo info) {
        Mob mob = (Mob) (Object) this;
        if (mob instanceof AbstractClientEntity && mob.m_217043_().m_188503_(10) != 0) {
            info.cancel();
        }
    }
}
