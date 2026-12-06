package dev.psa.pixelmonfps.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import dev.psa.pixelmonfps.client.WorldRenderScope;
import net.minecraft.client.Camera;
import net.minecraft.client.renderer.GameRenderer;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.LightTexture;
import org.joml.Matrix4f;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Includes Oculus's nested shadow rendering inside the level pass. */
@Mixin(value = LevelRenderer.class, remap = false)
public abstract class WorldPassMixin {
    private static final String RENDER_LEVEL = "m_109599_(Lcom/mojang/blaze3d/vertex/PoseStack;FJZ"
            + "Lnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/GameRenderer;"
            + "Lnet/minecraft/client/renderer/LightTexture;Lorg/joml/Matrix4f;)V";

    @Inject(method = RENDER_LEVEL, at = @At("HEAD"), require = 1, remap = false)
    private void psa$beginWorld(PoseStack pose, float partialTick, long limit, boolean outline,
            Camera camera, GameRenderer gameRenderer, LightTexture light, Matrix4f matrix,
            CallbackInfo info) {
        WorldRenderScope.begin();
    }

    @Inject(method = RENDER_LEVEL, at = @At("RETURN"), require = 1, remap = false)
    private void psa$endWorld(PoseStack pose, float partialTick, long limit, boolean outline,
            Camera camera, GameRenderer gameRenderer, LightTexture light, Matrix4f matrix,
            CallbackInfo info) {
        WorldRenderScope.end();
    }
}
